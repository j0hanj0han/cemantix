"""Garde-fous de euromillions.run() contre une page source pas encore à jour.

Cas réel : le 09/10/2026 à 21h25, euro-millions.com datait du 09/10 les numéros et le code
My Million du 06/10, et le site les a enregistrés comme tirage du 09/10.

Lancement : venv/bin/python3 -m unittest tests.test_euromillions_run
"""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from games import euromillions as em

DRAW_0206 = {"date": "2026-10-02", "balls": [3, 12, 14, 17, 37], "stars": [3, 12], "code": "AB 123 4567"}
DRAW_0610 = {"date": "2026-10-06", "balls": [18, 22, 32, 41, 48], "stars": [8, 10], "code": "QQ 000 0925"}


class RunGuardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "euromillions"
        self.archive = self.dir / "archive"
        self.archive.mkdir(parents=True)
        self.html = mock.MagicMock()
        for target, value in (
            ("EM_DIR", self.dir), ("EM_ARCHIVE", self.archive), ("_generate_all_html", self.html),
            ("fetch_jackpot_data", mock.MagicMock(return_value={})),
            ("get_em_next_jackpot", mock.MagicMock(return_value=None)),
            ("generate_unavailable_html", mock.MagicMock()),
        ):
            patcher = mock.patch.object(em, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _save(self, draw: dict, current: bool = False) -> None:
        (self.archive / f"{draw['date']}.json").write_text(json.dumps(draw), encoding="utf-8")
        if current:
            (self.dir / "solution.json").write_text(json.dumps(draw), encoding="utf-8")

    def _run(self, scraped: dict) -> dict | None:
        with mock.patch.object(em, "get_euromillions_latest", return_value=dict(scraped)):
            return em.run(date(2026, 10, 9))

    def test_page_pas_a_jour_le_tirage_n_est_pas_enregistre(self):
        self._save(DRAW_0206)
        self._save(DRAW_0610, current=True)
        result = self._run({**DRAW_0610, "date": "2026-10-09"})
        self.assertEqual(result["date"], "2026-10-06")
        self.assertFalse((self.archive / "2026-10-09.json").exists())
        self.html.assert_called_once()
        self.assertEqual(self.html.call_args.args[0], date(2026, 10, 6))

    def test_nouveau_tirage_avec_le_code_du_precedent(self):
        self._save(DRAW_0610, current=True)
        result = self._run({"date": "2026-10-09", "balls": [5, 20, 24, 31, 45], "stars": [5, 10],
                            "code": DRAW_0610["code"]})
        self.assertEqual(result["date"], "2026-10-09")
        saved = json.loads((self.archive / "2026-10-09.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["balls"], [5, 20, 24, 31, 45])
        self.assertEqual(saved["code"], "")

    def test_code_vide_complete_au_run_suivant(self):
        self._save(DRAW_0206)
        self._save({**DRAW_0610, "code": ""}, current=True)
        self._run(DRAW_0610)
        solution = json.loads((self.dir / "solution.json").read_text(encoding="utf-8"))
        self.assertEqual(solution["code"], "QQ 000 0925")
        archive = json.loads((self.archive / "2026-10-06.json").read_text(encoding="utf-8"))
        self.assertEqual(archive["code"], "QQ 000 0925")

    def test_code_du_tirage_precedent_jamais_recopie(self):
        self._save(DRAW_0206)
        self._save({**DRAW_0610, "code": ""}, current=True)
        self._run({**DRAW_0610, "code": DRAW_0206["code"]})
        solution = json.loads((self.dir / "solution.json").read_text(encoding="utf-8"))
        self.assertEqual(solution["code"], "")


class DonneesCorrigeesTest(unittest.TestCase):
    """L'historique réel ne contient plus deux tirages identiques."""

    def test_aucun_tirage_en_double(self):
        seen = {}
        for e in em.load_all_archives():
            key = (tuple(e["balls"]), tuple(e["stars"]))
            self.assertNotIn(key, seen, f"{e['date']} reprend les numéros du {seen.get(key)}")
            seen[key] = e["date"]


if __name__ == "__main__":
    unittest.main()
