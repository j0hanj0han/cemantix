"""Tests du solveur Cémantix (sans le modèle word2vec ni le réseau).

Lancement : venv/bin/python3 -m unittest tests.test_solver
Banc d'essai complet (modèle requis) : venv/bin/python -m tests.bench_cemantix_solver
"""

import unittest

import numpy as np

from games import solver as sv

WIKITEXT = """== {{langue|fr}} ==
=== {{S|étymologie}} ===
: Du latin ''[[evidens#la|evidens]]''.

=== {{S|adjectif|fr}} ===
'''évident''' {{pron|e.vi.dɑ̃|fr}}
# Qui se [[comprendre|comprend]] [[facilement]].
#* {{exemple|Une [[preuve]] évidente.}}

==== {{S|synonymes}} ====
* [[indiscutable]]
* [[clair]]
* {{lien|flagrant|fr}}
* [[aller de soi]]

==== {{S|antonymes}} ====
* [[abscons]]

==== {{S|traductions}} ====
* {{T|en}} : {{trad+|en|obvious}}

== {{langue|en}} ==
==== {{S|synonymes}} ====
* [[obvious]]
"""


class FakeModel:
    """Sous-ensemble de KeyedVectors utilisé par le solveur (vocabulaire trié par fréquence)."""

    def __init__(self, vectors: dict[str, list[float]]):
        self.index_to_key = list(vectors)
        self.key_to_index = {w: i for i, w in enumerate(self.index_to_key)}
        self._m = np.array([vectors[w] for w in self.index_to_key], dtype=np.float32)

    def __contains__(self, w):
        return w in self.key_to_index

    def __getitem__(self, w):
        return self._m[self.key_to_index[w]]

    def get_normed_vectors(self):
        return self._m / np.linalg.norm(self._m, axis=1, keepdims=True)


def unit(i: int, dim: int = 8, eps: float = 0.0) -> list[float]:
    v = np.full(dim, eps)
    v[i] = 1.0
    return v.tolist()


class ScoreTable:
    """Faux serveur : scores fixés à la main, refuse les mots inconnus, compte les requêtes."""

    def __init__(self, scores: dict[str, tuple[float, int | None]]):
        self.scores = scores
        self.calls: list[str] = []

    def __call__(self, word, puzzle_num):
        self.calls.append(word)
        if word not in self.scores:
            return None
        s, p = self.scores[word]
        return {"s": s, "p": p} if p is not None else {"s": s}


class MorphologyTests(unittest.TestCase):
    def test_candidates(self):
        self.assertTrue(sv.is_candidate("renverser"))
        self.assertTrue(sv.is_candidate("contre-pouvoir"))
        for w in ("c'", "aujourd'_hui", "ce", "donc", "Paris", "x2", "politico-"):
            self.assertFalse(sv.is_candidate(w), w)

    def test_inflections(self):
        self.assertEqual(sv.nominal_inflections("flagrant") & {"flagrante", "flagrants", "flagrantes"},
                         {"flagrante", "flagrants", "flagrantes"})
        self.assertIn("continentaux", sv.nominal_inflections("continental"))
        self.assertTrue({"renversé", "renversent", "renversait"} <= sv.inflections("renverser"))
        self.assertTrue({"entrevu", "entrevoit"} <= sv.inflections("entrevoir"))

    def test_fold(self):
        self.assertEqual(sv.fold("sincérité"), "sincerite")


class WiktionaryTests(unittest.TestCase):
    def test_parse_related_keeps_french_single_words_in_priority_order(self):
        self.assertEqual(sv.parse_related(WIKITEXT),
                         ["indiscutable", "clair", "flagrant", "abscons", "comprendre", "facilement"])

    def test_parse_related_composition(self):
        wt = ("== {{langue|fr}} ==\n=== {{S|étymologie}} ===\n:{{siècle|lang=fr}} "
              "{{composé de|renverser|-ment|lang=fr|m=oui}}.\n\n=== {{S|nom|fr}} ===\n"
              "# Action de [[renverser]].\n#* {{exemple|Un [[exemple]].}}\n")
        self.assertEqual(sv.parse_related(wt), ["renverser"])

    def test_parse_related_without_french_section(self):
        self.assertEqual(sv.parse_related("== {{langue|en}} ==\n[[obvious]]"), [])


class SpaceTests(unittest.TestCase):
    def setUp(self):
        self.model = FakeModel({
            "renversement": unit(0, eps=0.1), "renverser": unit(0, eps=0.2), "renversé": unit(0, eps=0.3),
            "renversements": unit(0, eps=0.15), "rendre": unit(1), "flagrant": unit(2),
            "flagrante": unit(3), "ce": unit(4), "c'": unit(5),
        })
        self.space = sv.Space(self.model)

    def test_vocabulary_excludes_junk_and_stopwords(self):
        self.assertNotIn("ce", self.space.index)
        self.assertNotIn("c'", self.space.index)

    def test_lemma_vector_mixes_inflected_forms(self):
        lem = self.space.vector("flagrant", "lem")
        self.assertGreater(lem[3], 0.1)          # flagrante y contribue
        self.assertAlmostEqual(float(np.linalg.norm(lem)), 1.0, places=5)

    def test_variants(self):
        variants = self.space.variants("renversement")
        self.assertIn("renverser", variants)
        self.assertNotIn("renversements", variants)  # simple pluriel du mot lui-même
        self.assertNotIn("rendre", variants)

    def test_nearest(self):
        self.assertEqual(self.space.nearest(self.space.vector("flagrant"), 1), ["flagrant"])


class SolveTests(unittest.TestCase):
    def _model(self):
        # 35 seeds sur des axes « froids » + mots du puzzle : 'renverser' est volontairement
        # loin de tout ce que la reconstruction peut viser.
        dim = 48
        vectors = {w: unit(i % 40 + 8, dim, eps=0.01 * (i + 1)) for i, w in enumerate(sv.SEEDS)}
        vectors.update({
            "renversement": unit(0, dim), "basculement": unit(0, dim, eps=0.05),
            "renverser": unit(1, dim), "évident": unit(2, dim), "flagrant": unit(3, dim),
            "patent": unit(2, dim, eps=0.05), "exagéré": unit(0, dim, eps=0.02),
        })
        return FakeModel(vectors)

    def test_hot_word_variant_found_right_away(self):
        """#1695 : 'renversement' à 999‰ → 'renverser' testé dans la foulée."""
        scores = {w: (0.0, None) for w in sv.SEEDS}
        scores.update({"renversement": (0.51, 999), "basculement": (0.3, 950), "renverser": (1.0, 1000)})
        scores["vie"] = (0.2, 600)
        server = ScoreTable(scores)
        model = self._model()
        orig = sv.reconstruct_target
        sv.reconstruct_target = lambda tried, m: m["renversement"] / np.linalg.norm(m["renversement"])
        try:
            word, tried = sv.solve(1695, "", model=model, score_fn=server, related_fn=None, verbose=False)
        finally:
            sv.reconstruct_target = orig
        self.assertEqual(word, "renverser")
        self.assertLessEqual(server.calls.index("renverser") - server.calls.index("renversement"), 3)

    def test_wiktionary_synonym_found(self):
        """#1732 : 'flagrant' est loin d''évident' dans le modèle local, mais synonyme au Wiktionnaire."""
        scores = {w: (0.0, None) for w in sv.SEEDS}
        scores.update({"évident": (0.53, 999), "patent": (0.45, 992), "flagrant": (1.0, 1000)})
        server = ScoreTable(scores)
        model = self._model()
        orig = sv.reconstruct_target
        sv.reconstruct_target = lambda tried, m: m["évident"] / np.linalg.norm(m["évident"])
        try:
            word, _ = sv.solve(1732, "", model=model, score_fn=server, verbose=False,
                               related_fn=lambda w: ["flagrant"] if w == "évident" else [])
        finally:
            sv.reconstruct_target = orig
        self.assertEqual(word, "flagrant")

    def test_rejected_words_are_not_requested_twice(self):
        server = ScoreTable({w: (0.01 * i, None) for i, w in enumerate(sv.SEEDS)})  # le reste est refusé
        word, _ = sv.solve(1, "", model=self._model(), score_fn=server, related_fn=None, verbose=False)
        self.assertIsNone(word)
        self.assertEqual(len(server.calls), len(set(server.calls)))

    def test_request_budget(self):
        server = ScoreTable({w: (0.0, None) for w in sv.SEEDS})
        sv.solve(1, "", model=self._model(), score_fn=server, related_fn=None, verbose=False, max_requests=40)
        self.assertLessEqual(len(server.calls), 40 + sv.BATCH)


if __name__ == "__main__":
    unittest.main()
