"""Banc d'essai hors-ligne du solveur Cémantix (games/solver.py).

L'API /score ne répond que pour le puzzle du jour : pour rejouer les puzzles archivés, on
simule le serveur. Son modèle n'est pas le modèle local, donc l'oracle mélange :
  - les vrais scores serveur connus : top-20 (`nearby_top`, ≥ 981‰) des archives, et pour
    #1732 le top-1000 complet (/nearby) + tous les scores relevés en direct
    (tests/fixtures/cemantix_1732.json) ;
  - ailleurs, un serveur simulé : cosinus local avec un vecteur cible décalé (--drift) plus
    un bruit propre à chaque mot (--noise), remis à l'échelle sous les vrais scores. Les mots
    refusés par le vrai serveur (fixture) et les formes fléchies (« exagéré ») sont refusés.
Les synonymes Wiktionnaire viennent de tests/fixtures/wiktionary_related.json (--online
pour compléter ce cache).

Lancement (modèle .bin à la racine du dépôt principal, ou --model) :
  venv/bin/python -m tests.bench_cemantix_solver
  venv/bin/python -m tests.bench_cemantix_solver --puzzles 1695 1697 1732 -v
  venv/bin/python -m tests.bench_cemantix_solver --solver /chemin/ancien_solver.py
"""

import os

# BLAS mono-thread : les processus du banc sont créés par fork (threads BLAS + fork = blocages)
for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_var, "1")

import argparse  # noqa: E402
import contextlib  # noqa: E402
import importlib.util  # noqa: E402
import inspect  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import multiprocessing as mp  # noqa: E402
import statistics  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from games import solver as current_solver  # noqa: E402

ARCHIVE = ROOT / "docs" / "cemantix" / "archive"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
LIVE_FIXTURE = FIXTURES / "cemantix_1732.json"
WIKI_FIXTURE = FIXTURES / "wiktionary_related.json"
MODEL_NAME = "frWac_non_lem_no_postag_no_phrase_200_cbow_cut100.bin"

# #1697 (entrevoir) : rattrapé à la main, pas de top-20 archivé. Mots chauds relevés dans le
# log du run raté (‰ réels), températures fixées aux médianes observées pour ces ‰.
EXTRA_TOPS = {
    1697: [("surgir", 999, 58.0), ("pressentir", 998, 53.0), ("insoupçonné", 992, 46.0)],
}


def find_model(explicit: str | None) -> str:
    for p in [explicit, ROOT / MODEL_NAME, ROOT.parent.parent.parent / MODEL_NAME]:
        if p and Path(p).exists():
            return str(p)
    sys.exit(f"Modèle {MODEL_NAME} introuvable (--model)")


def load_puzzles() -> list[dict]:
    """Puzzles archivés : {num, word, known: {mot: {"s", "p"} | None}}."""
    live = json.loads(LIVE_FIXTURE.read_text(encoding="utf-8")) if LIVE_FIXTURE.exists() else None
    puzzles = {}
    for f in sorted(ARCHIVE.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        num, word = d.get("puzzle_num"), d.get("word")
        if not num or not word:
            continue
        known = {x["word"]: {"s": x["similarity"] / 100, "p": x["percentile"]} for x in d.get("nearby_top") or []}
        for w, p, s in EXTRA_TOPS.get(num, []):
            known[w] = {"s": s / 100, "p": p}
        if live and live["puzzle_num"] == num:
            known.update(live["scores"])
            known.update({x["word"]: {"s": x["similarity"] / 100, "p": x["percentile"]} for x in live["nearby"]})
        known[word] = {"s": 1.0, "p": 1000}
        puzzles[num] = {"num": num, "word": word, "known": known, "date": d["date"]}
    return [puzzles[n] for n in sorted(puzzles)]


def server_rejects() -> set[str]:
    """Mots refusés par le vrai serveur (son vocabulaire ne dépend pas du puzzle)."""
    if not LIVE_FIXTURE.exists():
        return set()
    return {w for w, v in json.loads(LIVE_FIXTURE.read_text(encoding="utf-8"))["scores"].items() if v is None}


class SimServer:
    """Serveur Cémantix simulé pour un puzzle : `score(word)` → {"s", "p"} ou None."""

    def __init__(self, words: list[str], U: np.ndarray, puzzle: dict, inflected: set[str],
                 rejects: set[str], drift: float, noise: float, seed: int = 0):
        """`words`/`U` : vocabulaire et vecteurs unitaires de l'espace simulé (brut ou lemmes)."""
        idx = {w: i for i, w in enumerate(words)}
        rng = np.random.default_rng(puzzle["num"] + 100_000 * seed)
        t = U[idx[puzzle["word"]]].astype(np.float64)
        d = rng.standard_normal(t.shape)
        d -= (d @ t) * t
        t = t + drift * d / np.linalg.norm(d)
        sims = U @ (t / np.linalg.norm(t)) + noise * rng.standard_normal(len(U))

        self.known = puzzle["known"]
        top = [v for v in self.known.values() if v and v.get("p") is not None]
        floor = min(v["s"] for v in top)              # le plus bas des vrais scores du top
        others = np.array([w not in self.known for w in words])
        order = np.argsort(-np.where(others, sims, -np.inf))
        sims = sims * ((floor - 1e-4) / sims[order[0]])  # le meilleur mot simulé passe juste sous le top réel
        self.sims = sims
        self.idx = idx
        rank_of = np.empty(len(order), dtype=np.int64)
        rank_of[order] = np.arange(len(order))
        self.rank_of = rank_of                         # rang parmi les mots simulés
        self.n_top = len(top)
        self.reject = (inflected | rejects) - set(self.known)
        self.requests = 0

    def score(self, word: str, puzzle_num: int | None = None, delay: float = 0.0) -> dict | None:
        self.requests += 1
        if word in self.known:
            return self.known[word]
        if word in self.reject or word not in self.idx or not current_solver.is_candidate(word):
            return None
        i = self.idx[word]
        p = 1000 - self.n_top - int(self.rank_of[i])
        return {"s": round(float(self.sims[i]), 4), "p": p if p > 0 else None}


class WikiCache:
    def __init__(self, online: bool):
        self.online = online
        self.data = json.loads(WIKI_FIXTURE.read_text(encoding="utf-8")) if WIKI_FIXTURE.exists() else {}
        self.dirty = False

    def __call__(self, word: str) -> list[str]:
        if word not in self.data:
            if not self.online:
                return []
            self.data[word] = current_solver.wiktionary_related(word)
            self.dirty = True
        return self.data[word]

    def save(self):
        if self.dirty:
            FIXTURES.mkdir(exist_ok=True)
            WIKI_FIXTURE.write_text(json.dumps(self.data, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


def load_solver(path: str | None):
    if not path:
        return current_solver
    spec = importlib.util.spec_from_file_location("bench_other_solver", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_one(mod, model, space, puzzle, server, wiki) -> dict:
    t0 = time.time()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        if "score_fn" in inspect.signature(mod.solve).parameters:
            kwargs = {"model": model, "score_fn": server.score, "related_fn": wiki}
            if "space" in inspect.signature(mod.solve).parameters:
                kwargs["space"] = space
            word, tried = mod.solve(puzzle["num"], "", **kwargs)
        else:  # ancien solveur : on remplace score_word et le chargement du modèle
            from gensim.models import KeyedVectors
            mod.score_word = server.score
            orig = KeyedVectors.load_word2vec_format
            KeyedVectors.load_word2vec_format = lambda *a, **k: model
            try:
                word, tried = mod.solve(puzzle["num"], "")
            finally:
                KeyedVectors.load_word2vec_format = orig
    best = max(tried, key=tried.get) if tried else None
    return {"num": puzzle["num"], "word": puzzle["word"], "found": word == puzzle["word"],
            "tries": len(tried), "requests": server.requests, "best": best,
            "seconds": round(time.time() - t0, 1), "log": buf.getvalue()}


_G: dict = {}


def _worker(args):
    puzzle, opts = args
    if opts["oracle"] == "lem":
        words, U = _G["space"].words, _G["space"].lem
    else:
        words, U = _G["model"].index_to_key, _G["model"].get_normed_vectors()
    server = SimServer(words, U, puzzle, _G["inflected"], _G["rejects"], opts["drift"], opts["noise"], opts["seed"])
    return run_one(_G["mod"], _G["model"], _G["space"], puzzle, server, _G["wiki"])


def inflected_forms(space) -> set[str]:
    """Formes fléchies probables (le serveur ne connaît que les lemmes)."""
    out = set()
    for w in space.words:
        rank = space.index[w]
        for f in current_solver.inflections(w):
            if f != w and space.index.get(f, -1) > rank:
                out.add(f)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--solver", help="fichier solver.py à évaluer (défaut : games/solver.py)")
    ap.add_argument("--model")
    ap.add_argument("--puzzles", type=int, nargs="*", help="numéros (défaut : tous les puzzles archivés)")
    ap.add_argument("--oracle", choices=["lem", "raw"], default="lem",
                    help="espace du serveur simulé : lemmes (défaut, plus proche du vrai) ou modèle brut")
    ap.add_argument("--drift", type=float, default=0.6, help="décalage du vecteur cible simulé")
    ap.add_argument("--noise", type=float, default=0.075, help="bruit par mot du score simulé")
    ap.add_argument("--seed", type=int, default=0, help="tirage du bruit simulé (répéter pour comparer)")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--online", action="store_true", help="compléter le cache Wiktionnaire en ligne")
    ap.add_argument("--json", help="écrire les résultats détaillés dans ce fichier")
    ap.add_argument("-v", "--verbose", action="store_true", help="afficher les logs des puzzles ratés")
    ap.add_argument("--set", nargs="*", default=[], metavar="NOM=VALEUR",
                    help="surcharger une constante du solveur (ex. HOT_PERCENTILE=950)")
    args = ap.parse_args()

    from gensim.models import KeyedVectors
    model = KeyedVectors.load_word2vec_format(find_model(args.model), binary=True, unicode_errors="ignore")
    model.fill_norms()
    space = current_solver.Space(model)
    puzzles = load_puzzles()
    if args.puzzles:
        puzzles = [p for p in puzzles if p["num"] in set(args.puzzles)]
    mod = load_solver(args.solver)
    for item in args.set:
        name, value = item.split("=", 1)
        setattr(mod, name, type(getattr(mod, name))(value))
    _G.update(model=model, space=space, mod=mod, wiki=WikiCache(args.online),
              inflected=inflected_forms(space), rejects=server_rejects())
    opts = {"oracle": args.oracle, "drift": args.drift, "noise": args.noise, "seed": args.seed}

    t0 = time.time()
    jobs = 1 if args.online else args.jobs  # le cache Wiktionnaire n'est écrit que par ce processus
    if jobs > 1:
        with mp.get_context("fork").Pool(jobs) as pool:
            results = pool.map(_worker, [(p, opts) for p in puzzles], chunksize=1)
    else:
        results = [_worker((p, opts)) for p in puzzles]
    _G["wiki"].save()

    for r in results:
        if not r["found"] or args.verbose:
            mark = "✅" if r["found"] else "❌"
            print(f"{mark} #{r['num']} {r['word']:<16} {r['tries']:>4} mots {r['requests']:>5} req  meilleur={r['best']}")
            if args.verbose and not r["found"]:
                print("\n".join(r["log"].splitlines()[-25:]))
    found = [r for r in results if r["found"]]
    tries = [r["tries"] for r in found]
    reqs = [r["requests"] for r in results]
    print(f"\n{len(found)}/{len(results)} trouvés — mots scorés : médiane {statistics.median(tries) if tries else '-'}"
          f", p90 {sorted(tries)[int(0.9 * len(tries))] if tries else '-'}"
          f" — requêtes : médiane {statistics.median(reqs)} — {time.time() - t0:.0f}s")
    if args.json:
        Path(args.json).write_text(json.dumps([{k: v for k, v in r.items() if k != "log"} for r in results],
                                              ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
