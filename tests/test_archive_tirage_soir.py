"""Le dernier tirage Loto / EuroMillions a sa page d'archive dès le soir du tirage.

Avant, docs/<jeu>/archive/<date>.html n'était créée qu'au tirage suivant (3 à 4 jours
plus tard), alors que les recherches « loto 12 décembre 2026 » tombent surtout le soir
même et le lendemain (Google Trends, décembre 2026).

Lancement : venv/bin/python3 -m unittest tests.test_archive_tirage_soir
"""

import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import generate
from games import euromillions as em
from games import loto

LOTO_DRAWS = [  # du plus ancien au plus récent
    {"date": "2026-12-14", "draw_num": "26146", "balls": [3, 11, 25, 38, 44], "lucky_ball": 2},
    {"date": "2026-12-16", "draw_num": "26147", "balls": [1, 7, 19, 30, 49], "lucky_ball": 5},
    {"date": "2026-12-19", "draw_num": "26148", "balls": [6, 14, 22, 35, 41], "lucky_ball": 9},
]
EM_DRAWS = [
    {"date": "2026-12-11", "balls": [4, 9, 23, 31, 47], "stars": [2, 11]},
    {"date": "2026-12-15", "balls": [8, 16, 27, 33, 50], "stars": [1, 6]},
    {"date": "2026-12-18", "balls": [34, 36, 42, 44, 48], "stars": [2, 6]},
]


class _ArchiveSoirMixin:
    module = None        # loto ou em
    dir_attr = ""        # "LOTO_DIR" / "EM_DIR"
    archive_attr = ""    # "LOTO_ARCHIVE" / "EM_ARCHIVE"
    draws: list[dict] = []
    game = ""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / self.game
        self.archive = self.dir / "archive"
        self.archive.mkdir(parents=True)
        for target, value in ((self.dir_attr, self.dir), (self.archive_attr, self.archive)):
            patcher = mock.patch.object(self.module, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        og = mock.patch.object(self.module.og_images, "draw_result")
        og.start()
        self.addCleanup(og.stop)

        for d in self.draws:
            (self.archive / f"{d['date']}.json").write_text(json.dumps(d), encoding="utf-8")
        self.latest = self.draws[-1]
        self.module._generate_all_html(date.fromisoformat(self.latest["date"]), dict(self.latest))

    def _read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def test_page_du_dernier_tirage_creee_le_soir_meme(self):
        page = self.archive / f"{self.latest['date']}.html"
        self.assertTrue(page.exists())
        html = self._read(page)
        self.assertIn(f'<link rel="canonical" href="https://solution-du-jour.fr/{self.game}/archive/{self.latest["date"]}">', html)
        # Pas de tirage plus récent : le lien « suivant » renvoie vers la page du jeu.
        self.assertIn('<a class="nav-link" href="../">Prochain tirage &#8594;</a>', html)
        self.assertNotIn('<link rel="next"', html)
        self.assertIn(f'<link rel="prev" href="{self.draws[-2]["date"]}">', html)
        self.assertEqual(len(re.findall(r"<h1[ >]", html)), 1)

    def test_le_tirage_precedent_pointe_vers_la_nouvelle_page(self):
        html = self._read(self.archive / f"{self.draws[-2]['date']}.html")
        self.assertIn(f'<link rel="next" href="{self.latest["date"]}">', html)
        self.assertIn(f'href="{self.latest["date"]}">', html)

    def test_page_du_jeu_liee_a_la_page_du_tirage(self):
        html = self._read(self.dir / "index.html")
        self.assertIn(f'Page permanente de ce tirage : <a href="archive/{self.latest["date"]}">', html)

    def test_page_annuelle_et_index_des_archives_listent_le_dernier_tirage(self):
        year = self._read(self.archive / f"{self.latest['date'][:4]}.html")
        self.assertIn(f'href="{self.latest["date"]}"', year)
        index = self._read(self.archive / "index.html")
        self.assertIn(f'href="{self.latest["date"]}"', index)

    def test_sitemap_inclut_la_page_du_tirage(self):
        site_url = f"https://solution-du-jour.fr/{self.game}"
        urls = "\n".join(generate._game_sitemap(self.game, site_url, self.archive, self.latest["date"], year_pages=True))
        self.assertIn(f"<loc>{site_url}/archive/{self.latest['date']}</loc>", urls)


class LotoArchiveSoirTest(_ArchiveSoirMixin, unittest.TestCase):
    module = loto
    dir_attr, archive_attr = "LOTO_DIR", "LOTO_ARCHIVE"
    draws = LOTO_DRAWS
    game = "loto"


class EuroMillionsArchiveSoirTest(_ArchiveSoirMixin, unittest.TestCase):
    module = em
    dir_attr, archive_attr = "EM_DIR", "EM_ARCHIVE"
    draws = EM_DRAWS
    game = "euromillions"


if __name__ == "__main__":
    unittest.main()
