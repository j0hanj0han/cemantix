"""
Solveur Cémantix — triangulation d'embeddings (sans /nearby)
https://cemantix.certitudes.org/

Le modèle du serveur n'est PAS le modèle local : son vocabulaire ne contient que des
lemmes (il refuse « exagéré », « sait », « devenu »…) et ses cosinus diffèrent
(évident ↔ flagrant : 0,53 côté serveur, 0,17 en local). Le modèle local n'est qu'une
carte approximative de l'espace du serveur.

Algorithme :
  1. Seeds          : ~35 mots variés pour cartographier l'espace
  2. Reconstruction : estime le vecteur cible T par moindres carrés (X^+ · s), score les
                      voisins locaux de T non testés, ré-estime T tous les 10 mots
                      (le vivier de voisins s'élargit quand il est épuisé, au lieu
                      d'abandonner ; les mots refusés par le serveur ne sont jamais redemandés)
  3. Fin de partie  : dès qu'un mot atteint 990‰ (« mot chaud »), on teste en priorité,
                      à tour de rôle :
                      - ses variantes morphologiques (renversement → renverser) ;
                      - les voisins du barycentre des mots chauds, dans l'espace brut et
                        dans un espace « lemmes » (moyenne des formes fléchies : flagrant,
                        flagrante, flagrants, flagrantes), plus proche de celui du serveur ;
                      - ses synonymes / dérivés / antonymes Wiktionnaire (évident → flagrant) ;
                      - les voisins de chaque mot chaud.

Prérequis :
  pip install requests gensim numpy beautifulsoup4
  Modèle : frWac_non_lem_no_postag_no_phrase_200_cbow_cut100.bin (120 Mo)
    → https://embeddings.net/embeddings/frWac_non_lem_no_postag_no_phrase_200_cbow_cut100.bin

Lancement :
  python -m games.solver
  python -m games.solver --puzzle 1458
  python -m games.solver --model /chemin/vers/modele.bin

Banc d'essai hors-ligne : python -m tests.bench_cemantix_solver
"""

import argparse
import bisect
import math
import re
import sys
import time
import unicodedata
from collections.abc import Callable, Iterable

import numpy as np
from bs4 import BeautifulSoup

from core import _page_wikitext, _session

BASE_URL = "https://cemantix.certitudes.org"
HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded",
    "Origin": BASE_URL,
    "Referer": BASE_URL + "/",
}

SEEDS = [
    "vie", "mort", "amour", "temps", "monde", "homme", "femme", "enfant",
    "travail", "argent", "guerre", "paix", "liberté", "nature", "corps",
    "science", "art", "politique", "société", "histoire", "joie", "peur",
    "rouge", "grand", "vieux", "chien", "arbre", "montagne", "mer", "ville",
    "roi", "dieu", "soleil", "rêve", "silence",
]

VOCAB_SIZE = 100_000    # mots les plus fréquents du modèle (réponses archivées : rang max ≈ 62 500)
HOT_PERCENTILE = 990    # à partir de ce ‰, un mot déclenche la fin de partie
BATCH = 10              # mots scorés entre deux replanifications (fin de partie)
SIMILARITY_THRESHOLD = 0.1  # cosinus minimum avec T pour soumettre un candidat local
REC_FIRST = 300         # 1re liste de voisins de T (estimé sur les seeds seuls)
REC_TOPN = 100          # listes suivantes (vivier doublé quand il est épuisé)
REC_TOPN_MAX = 3200
REESTIMATE_EVERY = 10   # nouveaux mots scorés avant de ré-estimer T (25, 50, 100 : moins bon)
ENDGAME_DEPTH = 150     # profondeur max des listes de voisins en fin de partie
ENDGAME_RELATED = 3     # mots chauds dont on consulte le Wiktionnaire
ENDGAME_PER_HOT = 5     # mots chauds dont on explore aussi les voisins individuels
MAX_TRIES = 800         # mots scorés au maximum (garde-fou : watchdog de 45 min dans run_daily.sh)
MAX_REQUESTS = 1500     # requêtes /score au maximum, mots refusés compris

_WORD_RE = re.compile(r"[a-zàâäçéèêëîïôöùûüÿœæ]+(?:-[a-zàâäçéèêëîïôöùûüÿœæ]+)*")

# Mots-outils : jamais des solutions, et le serveur les refuse (ce, un, ne, donc…)
STOPWORDS = frozenset("""
    a à ai aie aient aies ait as au aucun aucune aussi autre aux avaient avais avait avec
    avez avoir avons ayant c ça car ce ceci cela celle celles celui cependant ces cet cette
    ceux chacun chaque chez ci comme comment d dans de des desquels donc dont du elle elles
    en encore es est et étaient étais était étant été êtes être eu eux fut ici il ils
    j je l la laquelle le lequel les lesquelles leur leurs lors lui m ma mais me même mes
    moi mon n ne ni nos notre nous on ont ou où par parce pas peu peut plus pour pourquoi
    qu quand que quel quelle quelles quels qui quoi s sa sans se sera serait ses si sien
    sienne soi soit son sont sous suis sur t ta te tes toi ton tous tout toute toutes très
    tu un une unes uns vers voici voilà vos votre vous y
""".split())

_ENDINGS = [  # (terminaison du lemme, terminaisons fléchies)
    ("al", ["aux", "ale", "ales"]), ("ail", ["aux"]), ("eux", ["euse", "euses"]),
    ("if", ["ive", "ives", "ifs"]), ("el", ["elle", "elles", "els"]),
    ("en", ["enne", "ennes", "ens"]), ("on", ["onne", "onnes", "ons"]),
    ("er", ["ère", "ères", "ers"]), ("eur", ["euse", "euses", "eurs", "rice", "rices"]),
    ("et", ["ette", "ettes", "ets"]), ("eau", ["eaux"]), ("au", ["aux"]), ("ou", ["oux", "ous"]),
]
_VERB_ER = ["e", "es", "ent", "é", "ée", "és", "ées", "ant", "ait", "aient", "a", "ons", "ez",
            "ai", "era", "erait", "eront", "èrent", "ais", "erons", "erez", "eraient", "ât", "asse"]
_VERB_IR = ["is", "it", "issent", "issait", "issaient", "issant", "i", "ie", "ies", "ira",
            "irait", "iront", "irent", "issons", "issez", "ait", "aient", "ant", "ent"]
_VERB_RE = ["s", "t", "ent", "ait", "aient", "ant", "u", "ue", "us", "ues", "it", "is", "ra",
            "rait", "i", "ie"]
_VERB_OIR = ["oit", "ois", "oient", "oyait", "oyaient", "oyant", "u", "ue", "us", "ues", "it", "is"]


# ── API ────────────────────────────────────────────────────────────────────────

def get_puzzle_number() -> int:
    resp = _session.get(BASE_URL, headers=HEADERS, timeout=10)
    soup = BeautifulSoup(resp.text, "html.parser")
    script = soup.find("script", id="script")
    if not script:
        raise RuntimeError("Impossible de trouver le numéro du puzzle.")
    return int(script["data-puzzle-number"])


api_calls = 0


def score_word(word: str, puzzle_num: int, delay: float = 0.2) -> dict | None:
    """Retourne {"s": cosine_sim, "p": percentile} ou None si mot inconnu/rate-limit.
    `p` n'est présent que pour les 1000 mots les plus proches de la solution."""
    global api_calls
    time.sleep(delay)
    try:
        resp = _session.post(
            f"{BASE_URL}/score?n={puzzle_num}",
            data=f"word={word}",
            headers=HEADERS,
            timeout=10,
        )
        data = resp.json()
        if "s" in data:
            api_calls += 1
            return data
        return None
    except Exception:
        return None


# ── Wiktionnaire ───────────────────────────────────────────────────────────────

# Sections du Wiktionnaire dont les liens sont de bons candidats, par ordre de priorité
_RELATED_SECTIONS = ("synonymes", "quasi-synonymes", "antonymes", "dérivés", "apparentés",
                     "apparentés étymologiques", "vocabulaire", "variantes", "étymologie")
_wiki_cache: dict[str, list[str]] = {}


def wiktionary_related(word: str) -> list[str]:
    """Synonymes, antonymes, dérivés… de `word` sur le Wiktionnaire (section française).
    Liste vide si la page n'existe pas ou si le réseau est indisponible."""
    if word in _wiki_cache:
        return _wiki_cache[word]
    try:
        wt = _page_wikitext(word) or ""
    except Exception:
        return []  # pas de cache : erreur réseau peut-être passagère
    _wiki_cache[word] = parse_related(wt)
    return _wiki_cache[word]


def _links(text: str) -> list[str]:
    """[[mot]], [[mot#fr|…]] ou {{lien|mot|fr}} — pas [[evidens#la|…]] (autre langue)."""
    return [a or b for a, b in re.findall(r"\[\[([^\]|#]+)(?:#fr)?[|\]]|\{\{lien\|([^}|]+)\|fr", text)]


def parse_related(wikitext: str) -> list[str]:
    """Extrait du wikitext (section française) les mots liés, par ordre de priorité :
    sections `_RELATED_SECTIONS`, puis base de composition ({{composé de|renverser|-ment}}),
    puis liens des définitions (« Action de [[renverser]] »)."""
    m = re.search(r"==\s*\{\{langue\|fr\}\}\s*==(.*?)(?=\n==\s*\{\{langue\||\Z)", wikitext, re.S)
    if not m:
        return []
    fr = m.group(1)
    sections = re.findall(r"\n=+\s*\{\{S\|([^}|]+)[^}]*\}\}\s*=+[^\n]*\n(.*?)(?=\n=+\s*\{\{S\||\Z)",
                          "\n" + fr, re.S)
    by_name: dict[str, list[str]] = {}
    for name, body in sections:
        by_name.setdefault(name.strip(), []).extend(_links(body))
    etymology = "\n".join(body for name, body in sections if name.strip() == "étymologie")
    by_name["composition"] = [part for args in re.findall(r"\{\{(?:composé de|dérivé de)\|([^}]*)\}\}", etymology)
                              for part in args.split("|") if "=" not in part]
    by_name["définitions"] = [w for line in fr.splitlines() if re.match(r"#[^*:]", line) for w in _links(line)]
    out: list[str] = []
    for name in _RELATED_SECTIONS[:-1] + ("composition", "définitions", "étymologie"):
        for w in by_name.get(name, []):
            w = w.strip().lower()
            if is_candidate(w) and w not in out:
                out.append(w)
    return out


# ── Affichage ──────────────────────────────────────────────────────────────────

def emoji_for(s: float, p) -> str:
    if s >= 1.0:             return "🥳 TROUVÉ !"
    if p is not None:
        if p >= 999:         return "😱"
        if p >= 990:         return "🔥"
        if p >= 900:         return "🥵"
    if s > 0:                return "😎"
    if s == 0:               return "🥶"
    return "🧊"


def display(word: str, s: float, p, attempt: int, tag: str = ""):
    p_str = f"{p:>4}‰" if p is not None else "    "
    print(f"  #{attempt:>3}  {word:<28} {s*100:>7.2f}°C  {p_str}  {emoji_for(s, p)} {tag}".rstrip())


# ── Morphologie ────────────────────────────────────────────────────────────────

def is_candidate(word: str) -> bool:
    """Mot plausible côté serveur : minuscules, lettres (et traits d'union), pas un mot-outil."""
    return bool(_WORD_RE.fullmatch(word)) and word not in STOPWORDS


def fold(word: str) -> str:
    """Minuscules sans accents (sincère / sincérité → sincere / sincerite)."""
    return "".join(c for c in unicodedata.normalize("NFD", word) if unicodedata.category(c) != "Mn")


def nominal_inflections(word: str) -> set[str]:
    """Pluriels et féminins plausibles d'un nom / adjectif (flagrant → flagrante, flagrants…)."""
    forms = {word, word + "s", word + "e", word + "es", word + "x"}
    for end, subs in _ENDINGS:
        if word.endswith(end):
            forms.update(word[:-len(end)] + s for s in subs)
    return forms


def inflections(word: str) -> set[str]:
    """Formes fléchies plausibles d'un lemme (règles approximatives, à filtrer par le vocabulaire)."""
    forms = nominal_inflections(word)
    if len(word) > 4:
        if word.endswith("er"):
            forms.update(word[:-2] + s for s in _VERB_ER)
        if word.endswith("ir"):
            forms.update(word[:-2] + s for s in _VERB_IR)
            forms.update((word[:-3] + "s", word[:-3] + "t"))          # sentir → sens, sent
        if word.endswith("re"):
            forms.update(word[:-2] + s for s in _VERB_RE)
    if len(word) > 5 and word.endswith("oir"):
        forms.update(word[:-3] + s for s in _VERB_OIR)
    return forms


def _common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


class Space:
    """Vocabulaire candidat du modèle local, avec deux espaces de recherche :
    - `raw` : vecteurs du modèle normalisés ;
    - `lem` : pour chaque mot, moyenne (pondérée par la fréquence) de ses formes fléchies
      présentes dans le vocabulaire. Le serveur travaille sur des lemmes : cet espace
      s'en rapproche (corrélation avec ses scores 0,47 → 0,65 sur le puzzle #1732)."""

    def __init__(self, model, vocab_size: int = VOCAB_SIZE):
        self.words = [w for w in model.index_to_key[:vocab_size] if is_candidate(w)]
        self.index = {w: i for i, w in enumerate(self.words)}
        normed = model.get_normed_vectors()
        rows = [model.key_to_index[w] for w in self.words]
        self.raw = normed[rows]
        weights = 1.0 / (np.arange(len(model.index_to_key)) + 200.0)   # loi de Zipf sur le rang
        lem = np.empty_like(self.raw)
        for i, w in enumerate(self.words):
            forms = [model.key_to_index[f] for f in inflections(w) if f in model.key_to_index]
            v = weights[forms] @ normed[forms]
            lem[i] = v / np.linalg.norm(v)
        self.lem = lem
        self._folded = sorted((fold(w), w) for w in self.words)
        self._folded_keys = [f for f, _ in self._folded]
        self._variants: dict[tuple[str, int], list[str]] = {}

    def vector(self, word: str, space: str = "raw") -> np.ndarray | None:
        i = self.index.get(word)
        return None if i is None else getattr(self, space)[i]

    def nearest(self, query: np.ndarray, topn: int, space: str = "raw", min_sim: float = -1.0) -> list[str]:
        """Les `topn` mots les plus proches de `query` (vecteur unitaire), du plus proche au
        moins proche, en s'arrêtant sous le cosinus `min_sim`."""
        sims = getattr(self, space) @ query
        topn = min(topn, len(sims))
        idx = np.argpartition(-sims, topn - 1)[:topn]
        return [self.words[i] for i in idx[np.argsort(-sims[idx])] if sims[i] >= min_sim]

    def variants(self, word: str, limit: int = 3) -> list[str]:
        """Mots de même famille, triés par proximité avec `word` : préfixe commun (sans accents)
        d'au moins 5 lettres et 60 % du plus court des deux mots (renversement → renverser,
        sincérité → sincère). Les simples pluriels / féminins d'une autre variante sont écartés."""
        key = (word, limit)
        if key not in self._variants:
            self._variants[key] = self._find_variants(word)[:limit]
        return self._variants[key]

    def _find_variants(self, word: str) -> list[str]:
        f = fold(word)
        if len(f) < 5 or word not in self.index:
            return []
        lo = bisect.bisect_left(self._folded_keys, f[:5])
        hi = bisect.bisect_right(self._folded_keys, f[:5] + "\uffff")
        found = [w for fk, w in self._folded[lo:hi]
                 if _common_prefix(fk, f) >= max(5, math.ceil(0.6 * min(len(fk), len(f))))]
        derived = set().union(*(nominal_inflections(o) - {o} for o in found))
        found = [w for w in found if w != word and w not in derived]
        v = self.vector(word)
        return sorted(found, key=lambda w: -float(self.raw[self.index[w]] @ v))


# ── Reconstruction ─────────────────────────────────────────────────────────────

def reconstruct_target(tried: dict[str, float], model) -> np.ndarray | None:
    """
    Estime le vecteur cible T par moindres carrés.
    cosine(embed(w_i), T) ≈ tried[w_i]  →  X · T ≈ s  →  T = X^+ · s
    Les lignes de X sont normalisées : le serveur renvoie des cosinus, pas des produits
    scalaires (sur le banc d'essai : médiane 65 → 55 mots scorés).
    Plus on a de probes (surtout avec des scores élevés), plus c'est précis.
    """
    words = [w for w in tried if w in model and tried[w] > -0.5]
    if len(words) < 5:
        return None
    X = np.array([model[w] for w in words], dtype=np.float32)
    X /= np.linalg.norm(X, axis=1, keepdims=True)
    s = np.array([tried[w] for w in words], dtype=np.float32)
    T, _, _, _ = np.linalg.lstsq(X, s, rcond=None)
    norm = np.linalg.norm(T)
    return T / norm if norm > 1e-9 else None


def _round_robin(lists: Iterable[list[str]]) -> list[str]:
    lists = [lst for lst in lists if lst]
    out, seen = [], set()
    for i in range(max((len(lst) for lst in lists), default=0)):
        for lst in lists:
            if i < len(lst) and lst[i] not in seen:
                seen.add(lst[i])
                out.append(lst[i])
    return out


def endgame_candidates(hot: list[str], tried: dict[str, float], space: Space,
                       related_fn: Callable[[str], list[str]] | None) -> list[str]:
    """Candidats de fin de partie à partir des mots chauds (triés par score décroissant)."""
    known = [w for w in hot if w in space.index]
    lists: list[list[str]] = [space.variants(w) for w in hot]
    if known:
        weights = np.array([tried[w] for w in known])
        for sp in ("lem", "raw"):
            centroid = weights @ np.stack([space.vector(w, sp) for w in known])
            lists.append(space.nearest(centroid, ENDGAME_DEPTH, sp))
    if related_fn:
        lists.extend(related_fn(w) for w in hot[:ENDGAME_RELATED])
    for w in known[:ENDGAME_PER_HOT]:
        lists.append(space.nearest(space.vector(w, "lem"), ENDGAME_DEPTH // 3, "lem"))
        lists.append(space.nearest(space.vector(w, "raw"), ENDGAME_DEPTH // 3, "raw"))
    return _round_robin(lists)


# ── Solveur principal ──────────────────────────────────────────────────────────

def solve(puzzle_num: int, model_path: str, *, model=None, space: Space | None = None,
          score_fn: Callable[[str, int], dict | None] | None = None,
          related_fn: Callable[[str], list[str]] | None = wiktionary_related,
          max_tries: int = MAX_TRIES, max_requests: int = MAX_REQUESTS, verbose: bool = True):
    """Résout le puzzle `puzzle_num`. Retourne (mot, {mot: score}) ou (None, {…}).
    `model`, `space`, `score_fn` et `related_fn` servent au banc d'essai et aux tests."""
    global api_calls
    api_calls = 0
    out = print if verbose else (lambda *a, **k: None)
    score_fn = score_fn or score_word

    if model is None:
        try:
            from gensim.models import KeyedVectors
        except ImportError:
            print("❌  pip install gensim")
            sys.exit(1)
        out(f"Chargement du modèle : {model_path} …")
        model = KeyedVectors.load_word2vec_format(model_path, binary=True, unicode_errors="ignore")
        out(f"Vocabulaire : {len(model.key_to_index):,} mots\n")
    if space is None:
        space = Space(model)

    tried: dict[str, float] = {}
    pct: dict[str, int] = {}
    rejected: set[str] = set()   # mots inconnus du serveur : ne pas les redemander
    requests = 0
    t_start = time.time()

    def log_stats():
        out(f"   [stats] {len(tried)} mots scorés, {requests} requêtes — {time.time() - t_start:.0f}s écoulées\n")

    def probe(word: str, tag: str = "") -> bool:
        nonlocal requests
        requests += 1
        result = score_fn(word, puzzle_num)
        if result is None:
            rejected.add(word)
            return False
        s, p = result["s"], result.get("p")
        tried[word] = s
        if p is not None:
            pct[word] = p
        if verbose:
            display(word, s, p, len(tried), tag)
        return s >= 1.0

    # ── Phase 1 : Seeds ───────────────────────────────────────────────────────
    out(f"🌱 Puzzle #{puzzle_num} — Phase 1 : seeds\n")
    for word in SEEDS:
        if word in model and probe(word):
            log_stats()
            return word, tried
    log_stats()
    if not tried:
        out("❌ Aucune réponse API obtenue (site inaccessible ou bloqué).")
        return None, tried

    # ── Phases 2-3 : reconstruction itérative + fin de partie ─────────────────
    out("🔁 Phase 2 : reconstruction itérative (fin de partie dès 990‰)\n")

    def fresh(words: Iterable[str]) -> list[str]:
        return [w for w in words if w not in tried and w not in rejected]

    def reconstruction_candidates(first: bool) -> list[str]:
        """Voisins non testés de T ré-estimé ; le vivier double quand il est épuisé."""
        nonlocal rec_pool
        T = reconstruct_target(tried, model)
        if T is None:
            return []
        pool = REC_FIRST if first else rec_pool
        while True:
            rec = fresh(space.nearest(T, pool, min_sim=SIMILARITY_THRESHOLD))
            if rec or pool >= REC_TOPN_MAX:
                if not first:
                    rec_pool = pool
                return rec
            pool *= 2
            out(f"   (vivier élargi à {pool} voisins de T)")

    rec_pool = REC_TOPN
    rec_queue: list[str] = []
    estimated_at = None   # len(tried) à la dernière estimation de T
    endgame_announced = False
    next_report = 50
    while len(tried) < max_tries and requests < max_requests:
        hot = sorted((w for w, p in pct.items() if p >= HOT_PERCENTILE), key=tried.get, reverse=True)
        batch: list[tuple[str, str]] = []
        if hot:
            if not endgame_announced:
                out(f"\n🔥 Fin de partie : '{hot[0]}' ≥ {HOT_PERCENTILE}‰\n")
                endgame_announced = True
            batch = [(w, "[fin]") for w in fresh(endgame_candidates(hot, tried, space, related_fn))[:BATCH]]
        if len(batch) < BATCH:
            rec_queue = fresh(rec_queue)
            if not rec_queue or (estimated_at is not None and len(tried) - estimated_at >= REESTIMATE_EVERY):
                rec_queue = reconstruction_candidates(first=estimated_at is None)
                estimated_at = len(tried)
            taken = {w for w, _ in batch}
            batch += [(w, "") for w in rec_queue if w not in taken][:BATCH - len(batch)]
        if not batch:
            out("   Plus de nouveaux candidats, arrêt.")
            break

        for word, tag in batch:
            if probe(word, tag):
                log_stats()
                return word, tried
            if pct.get(word, 0) >= HOT_PERCENTILE:
                break  # nouveau mot chaud : replanifier tout de suite
            if len(tried) >= next_report:
                next_report += 50
                best = max(tried, key=tried.get)
                out(f"\n   Meilleur jusqu'ici : '{best}' ({tried[best]*100:.2f}°C) — {len(tried)} essais")
                log_stats()

    best = max(tried, key=tried.get)
    out(f"❌ Non trouvé après {len(tried)} essais. Meilleur : '{best}' ({tried[best]*100:.2f}°C)")
    log_stats()
    return None, tried


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Solveur Cémantix")
    parser.add_argument("--puzzle", type=int, default=None)
    parser.add_argument(
        "--model",
        default="frWac_non_lem_no_postag_no_phrase_200_cbow_cut100.bin",
        help="Chemin vers le modèle word2vec .bin de Fauconnier",
    )
    args = parser.parse_args()

    puzzle_num = args.puzzle or get_puzzle_number()
    print(f"Puzzle du jour : #{puzzle_num}\n")

    word, tried = solve(puzzle_num, args.model)
    if word:
        print(f"\n🎉 Réponse : {word}")


if __name__ == "__main__":
    main()
