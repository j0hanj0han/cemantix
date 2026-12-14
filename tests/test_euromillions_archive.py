"""Tests de la page « derniers tirages » EuroMillions (docs/euromillions/archive/index.html).

Lancement : venv/bin/python3 -m unittest tests.test_euromillions_archive
"""

import json
import re
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from games import euromillions as em


def _draws(n: int, newest: date) -> list[dict]:
    """`n` tirages fictifs, du plus récent au plus ancien, tous différents."""
    out = []
    for i in range(n):
        d = newest - timedelta(days=3 * i + (i % 2))
        out.append({"date": d.isoformat(), "balls": [1 + i % 46, 2 + i % 46, 3 + i % 46, 4 + i % 46, 5 + i % 46],
                    "stars": [1 + i % 11, 2 + i % 11]})
    return out


class ArchiveIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(em, "EM_ARCHIVE", Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.entries = _draws(120, date(2026, 12, 11))
        self.latest = self.entries[0]["date"]
        years = {"2026": self.entries[1:]}
        em.generate_archive_index(self.entries, years, recent_limit=50, latest_date=self.latest)
        self.html = (Path(self.tmp.name) / "index.html").read_text(encoding="utf-8")

    def test_title_h1_et_description_visent_les_derniers_tirages(self):
        h = self.html
        first_year = self.entries[-1]["date"][:4]
        self.assertIn(f"<title>50 derniers tirages EuroMillions et historique depuis {first_year}</title>", h)
        self.assertIn("<h1>Les 50 derniers tirages EuroMillions</h1>", h)
        desc = re.search(r'<meta name="description" content="([^"]*)"', h).group(1)
        self.assertTrue(desc.startswith("Les 50 derniers tirages EuroMillions jusqu'au vendredi 11 décembre 2026"))
        self.assertLessEqual(len(desc), 160)

    def test_tableau_de_50_lignes_avec_le_dernier_tirage_en_tete(self):
        rows = re.findall(r"<tr><td class=\"ta-r muted\">(\d+)</td>(.*?)</tr>", self.html)
        self.assertEqual([int(n) for n, _ in rows], list(range(1, 51)))
        # Le dernier tirage n'a pas de page d'archive : sa ligne renvoie vers la page du dernier tirage.
        self.assertIn('<a href="../">', rows[0][1])
        self.assertIn(f'<a href="{self.entries[1]["date"]}">', rows[1][1])
        # Les étoiles sont dans leur propre colonne (elles étaient masquées sur mobile dans l'ancienne liste).
        first = self.entries[0]
        self.assertIn("&#9733; " + "&ensp;".join(map(str, first["stars"])), rows[0][1])

    def test_json_ld_valide(self):
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', self.html, re.S)
        types = [json.loads(b)["@type"] for b in blocks]
        self.assertIn("CollectionPage", types)
        self.assertIn("BreadcrumbList", types)
        page = next(json.loads(b) for b in blocks if json.loads(b)["@type"] == "CollectionPage")
        self.assertEqual(page["dateModified"], self.latest)

    def test_peu_de_tirages(self):
        """Avec moins de 50 tirages, le compte affiché suit le nombre réel."""
        em.generate_archive_index(self.entries[:7], None, recent_limit=50, latest_date=self.latest)
        h = (Path(self.tmp.name) / "index.html").read_text(encoding="utf-8")
        self.assertIn("<h1>Les 7 derniers tirages EuroMillions</h1>", h)
        self.assertEqual(len(re.findall(r'<tr><td class="ta-r muted">', h)), 7)


if __name__ == "__main__":
    unittest.main()
