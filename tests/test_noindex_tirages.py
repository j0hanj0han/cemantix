"""Tirages Loto / EuroMillions d'avant 2026 : en ligne et liés, mais hors index et hors sitemap.

Lancement : venv/bin/python3 -m unittest tests.test_noindex_tirages
"""

import json
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import core
import generate
from games import euromillions as em
from games import loto

INDEX = '<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">'
NOINDEX = '<meta name="robots" content="noindex, follow">'


class DrawRobotsTest(unittest.TestCase):
    def test_bascule_au_premier_janvier_2026(self):
        self.assertFalse(core.draw_indexable(date(2025, 12, 31)))
        self.assertTrue(core.draw_indexable(date(2026, 1, 1)))
        self.assertTrue(core.draw_indexable(date(2027, 1, 2)))
        self.assertEqual(core.draw_robots(date(2004, 2, 13)), "noindex, follow")
        self.assertIn("index, follow", core.draw_robots(date(2026, 1, 1)))
        self.assertNotIn("noindex", core.draw_robots(date(2026, 1, 1)))

    def test_robots_txt_laisse_google_relire_les_pages(self):
        # Une page bloquée dans robots.txt ne serait jamais relue : Google ne verrait pas le noindex.
        robots = (Path(__file__).resolve().parent.parent / "docs" / "robots.txt").read_text(encoding="utf-8")
        self.assertNotRegex(robots, r"(?im)^disallow:\s*/\S*")


class _NoindexMixin:
    module = None
    game = dir_attr = archive_attr = ""
    draws: list[dict] = []   # deux tirages avant 2026, deux à partir de 2026

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / self.game
        self.archive = self.dir / "archive"
        self.archive.mkdir(parents=True)
        for patcher in (mock.patch.object(self.module, self.dir_attr, self.dir),
                        mock.patch.object(self.module, self.archive_attr, self.archive),
                        mock.patch.object(self.module.og_images, "draw_result")):
            patcher.start()
            self.addCleanup(patcher.stop)
        for d in self.draws:
            (self.archive / f"{d['date']}.json").write_text(json.dumps(d), encoding="utf-8")
        latest = self.draws[-1]
        self.module._generate_all_html(date.fromisoformat(latest["date"]), dict(latest))

    def _robots(self, path: Path) -> list[str]:
        return re.findall(r'<meta name="robots"[^>]*>', path.read_text(encoding="utf-8"))

    def test_balise_de_chaque_tirage(self):
        for d in self.draws:
            expected = NOINDEX if d["date"] < "2026" else INDEX
            self.assertEqual(self._robots(self.archive / f"{d['date']}.html"), [expected], d["date"])

    def test_listes_et_page_du_jeu_restent_indexees(self):
        for page in (self.archive / "2025.html", self.archive / "2026.html",
                     self.archive / "index.html", self.dir / "index.html"):
            self.assertEqual(self._robots(page), [INDEX], page.name)

    def test_ancien_tirage_toujours_lie_depuis_la_liste_annuelle(self):
        html = (self.archive / "2025.html").read_text(encoding="utf-8")
        for d in self.draws:
            if d["date"] < "2026":
                self.assertIn(f'href="{d["date"]}"', html)

    def test_sitemap(self):
        base = f"https://solution-du-jour.fr/{self.game}"
        entries = generate._game_sitemap(self.game, base, self.archive, self.draws[-1]["date"],
                                         year_pages=True, indexable=core.draw_indexable)
        locs = re.findall(r"<loc>(.*?)</loc>", "\n".join(entries))
        recent = sorted((d["date"] for d in self.draws if d["date"] >= "2026"), reverse=True)
        self.assertEqual(locs, [f"{base}/", f"{base}/archive/", f"{base}/archive/2026", f"{base}/archive/2025"]
                         + [f"{base}/archive/{d}" for d in recent])


class LotoNoindexTest(_NoindexMixin, unittest.TestCase):
    module, game, dir_attr, archive_attr = loto, "loto", "LOTO_DIR", "LOTO_ARCHIVE"
    draws = [
        {"date": "2025-12-29", "draw_num": "25156", "balls": [3, 11, 25, 38, 44], "lucky_ball": 2},
        {"date": "2025-12-31", "draw_num": "25157", "balls": [1, 7, 19, 30, 49], "lucky_ball": 5},
        {"date": "2026-01-03", "draw_num": "26001", "balls": [6, 14, 22, 35, 41], "lucky_ball": 9},
        {"date": "2026-01-05", "draw_num": "26002", "balls": [2, 8, 20, 33, 47], "lucky_ball": 1},
    ]


class EuroMillionsNoindexTest(_NoindexMixin, unittest.TestCase):
    module, game, dir_attr, archive_attr = em, "euromillions", "EM_DIR", "EM_ARCHIVE"
    draws = [
        {"date": "2025-12-26", "balls": [4, 9, 23, 31, 47], "stars": [2, 11]},
        {"date": "2025-12-30", "balls": [8, 16, 27, 33, 50], "stars": [1, 6]},
        {"date": "2026-01-02", "balls": [34, 36, 42, 44, 48], "stars": [2, 6]},
        {"date": "2026-01-06", "balls": [5, 12, 18, 29, 40], "stars": [3, 9]},
    ]


if __name__ == "__main__":
    unittest.main()
