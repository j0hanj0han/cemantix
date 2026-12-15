"""Tests du gabarit commun (thème « Portail clair ») : core.page_shell / render_page.

Lancement : venv/bin/python3 -m unittest tests.test_template
"""

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import core
from games import evergreen

HEAD = """  <title>Titre de test</title>
  <meta name="description" content="Description de test">
  <link rel="canonical" href="https://solution-du-jour.fr/loto/">"""

BREADCRUMB = core.breadcrumb_html([("Accueil", "https://solution-du-jour.fr/"), ("Loto", "https://solution-du-jour.fr/loto/")])


class PageShellTest(unittest.TestCase):
    def setUp(self):
        self.html = core.page_shell(
            head=HEAD, h1="Résultats du Loto", game="loto",
            header_extra='<p class="subtitle">Sous-titre</p>',
            body=f"{BREADCRUMB}\n<article><p>Contenu</p></article>",
            footer_note="<p>Note propre à la page</p>",
            scripts="<script>var x = 1;</script>",
        )

    def test_head_commun_et_propre_a_la_page(self):
        h = self.html
        self.assertTrue(h.startswith("<!DOCTYPE html>\n<html lang=\"fr\">"))
        for tag in ('<meta charset="UTF-8">', 'href="/favicon.svg"', HEAD.strip(),
                    f'<link rel="stylesheet" href="{core.CSS_HREF}">', "data-goatcounter="):
            self.assertIn(tag, h)
        # les balises propres à la page restent dans <head>
        self.assertLess(h.index("<title>"), h.index("</head>"))

    def test_un_seul_h1_dans_main_apres_le_fil_d_ariane(self):
        h = self.html
        self.assertEqual(h.count("<h1"), 1)
        main = h[h.index("<main"):h.index("</main>")]
        self.assertIn("<h1>Résultats du Loto</h1>", main)
        self.assertLess(main.index('class="breadcrumb"'), main.index("<h1>"))
        self.assertEqual(h.count('class="breadcrumb"'), 1)
        self.assertLess(main.index("Sous-titre"), main.index('<div class="content">'))

    def test_jeu_courant_couleur_et_menu(self):
        h = self.html
        self.assertIn('<body data-game="loto">', h)
        self.assertIn('<a href="/loto/" aria-current="page">', h)
        self.assertEqual(h.count('aria-current="page"'), 1)
        self.assertIn('class="nav-group is-current"', h)

    def test_navigation_et_pied_de_page(self):
        h = self.html
        for _, _, path, *_ in core.NAV_WORD_GAMES + core.NAV_LOTTERIES + core.NAV_TOOLS:
            self.assertIn(f'href="{path}"', h)
        footer = h[h.index('<footer class="site-footer">'):]
        self.assertIn("Note propre à la page", footer)
        self.assertIn("09 74 75 13 13", footer)
        self.assertLess(h.index("var x = 1"), h.index("</body>"))
        self.assertGreater(h.index("var x = 1"), h.index("</footer>"))

    def test_sans_mesure_d_audience(self):
        h = core.page_shell(head=HEAD, h1="Indisponible", body="<p>x</p>", analytics=False)
        self.assertNotIn("goatcounter", h)
        self.assertIn("<body>", h)
        self.assertNotIn("aria-current", h)


class RenderPageTest(unittest.TestCase):
    def test_metadonnees_seo(self):
        h = core.render_page(
            title="Calcul gain Keno", description="Desc", canonical="https://solution-du-jour.fr/keno/calcul-gains/",
            h1="Calcul des gains", body_html="<p>Corps</p>", game="keno",
            breadcrumb=[("Accueil", "https://solution-du-jour.fr/"), ("Keno", "https://solution-du-jour.fr/keno/")],
            jsonld=[{"@context": "https://schema.org", "@type": "WebPage", "name": "x"}],
            footer_links='<a href="../">Keno</a>',
        )
        for tag in ("<title>Calcul gain Keno</title>", '<meta name="description" content="Desc">',
                    '<link rel="canonical" href="https://solution-du-jour.fr/keno/calcul-gains/">',
                    '<meta property="og:title" content="Calcul gain Keno">', 'name="twitter:card"',
                    'name="robots" content="index, follow'):
            self.assertIn(tag, h)
        blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">\s*(.*?)\s*</script>', h, re.S)]
        self.assertEqual({b["@type"] for b in blocks}, {"BreadcrumbList", "WebPage"})
        self.assertIn('<body data-game="keno">', h)
        self.assertIn('<a href="../">Keno</a>', h)


class OtherGamesTest(unittest.TestCase):
    def test_exclut_le_jeu_courant_et_garde_les_liens_propres(self):
        h = core.other_games_html("sutom", [("Simulateur de gains", "simulateur/")])
        self.assertNotIn('href="/sutom/"', h)
        self.assertIn('href="simulateur/"', h)
        self.assertEqual(h.count("<li"), 1 + len(core.NAV_WORD_GAMES) + len(core.NAV_LOTTERIES) - 1)


class ResponsibleStripTest(unittest.TestCase):
    def test_bandeau_18_sur_les_loteries_seulement(self):
        for game in ("loto", "euromillions", "keno"):
            h = core.page_shell(head=HEAD, h1="x", body="<p>x</p>", game=game)
            head = h[h.index('<div class="page-head">'):h.index('<div class="content">')]
            self.assertIn('class="rg-strip"', head, game)
            self.assertIn('href="/jeu-responsable/"', head)
        for game in ("sutom", None):
            self.assertNotIn("rg-strip", core.page_shell(head=HEAD, h1="x", body="<p>x</p>", game=game))

    def test_pied_de_page_pages_de_confiance(self):
        footer = core.site_footer_html()
        for path in ("/a-propos/", "/jeu-responsable/", "/mentions-legales/"):
            self.assertIn(f'href="{path}"', footer)


class DateStripTest(unittest.TestCase):
    PAST = ["2026-11-25", "2026-11-23", "2026-11-21", "2026-11-18", "2026-11-16", "2026-11-14", "2026-11-11"]

    def _items(self, html):
        return re.findall(r'<li>(<a class="ds-item" href="([^"]*)"|<span class="ds-item is-current")', html)

    def test_archive_au_milieu_de_la_fenetre(self):
        h = core.date_strip_html("loto", "2026-11-28", self.PAST, current="2026-11-21")
        hrefs = [href for _, href in self._items(h)]
        # du plus ancien au plus récent ; la page courante n'est pas un lien ; le dernier tirage pointe vers ../
        self.assertEqual(hrefs, ["2026-11-14", "2026-11-16", "2026-11-18", "", "2026-11-23", "2026-11-25", "../"])
        self.assertIn('aria-current="date"', h)
        self.assertIn('aria-label="Autres tirages"', h)
        self.assertIn("Loto du samedi 21 novembre 2026", h)

    def test_page_du_jour_en_dernier(self):
        h = core.date_strip_html("cemantix", "2026-11-29", ["2026-11-28", "2026-11-27"])
        hrefs = [href for _, href in self._items(h)]
        self.assertEqual(hrefs, ["archive/2026-11-27", "archive/2026-11-28", ""])
        self.assertIn('aria-label="Autres jours"', h)

    def test_archive_la_plus_ancienne(self):
        h = core.date_strip_html("loto", "2026-11-28", self.PAST, current="2026-11-11")
        self.assertEqual(len(self._items(h)), 7)
        self.assertEqual(self._items(h)[0][1], "")   # la page courante est la première

    def test_place_sous_le_h1(self):
        strip = core.date_strip_html("sutom", "2026-11-29", ["2026-11-28"])
        h = core.page_shell(head=HEAD, h1="x", body="<p>x</p>", game="sutom", date_strip=strip)
        head = h[h.index('<div class="page-head">'):h.index('<div class="content">')]
        self.assertLess(head.index("<h1>"), head.index('class="date-strip"'))


class AsideTest(unittest.TestCase):
    def test_colonne_par_defaut_des_pages_de_jeu(self):
        h = core.page_shell(head=HEAD, h1="x", body="<p>x</p>", game="loto")
        aside = h[h.index('<aside class="sidebar"'):h.index("</aside>")]
        for _, url in core.GAME_LINKS["loto"]:
            self.assertIn(f'href="{url}"', aside)
        self.assertIn(core.DRAW_SCHEDULE["loto"], aside)
        self.assertIn("Autres jeux du jour", aside)
        self.assertLess(h.index('<div class="content">'), h.index('<aside class="sidebar"'))

    def test_sans_colonne(self):
        for kwargs in ({"game": None}, {"game": "loto", "aside": ""}):
            h = core.page_shell(head=HEAD, h1="x", body="<p>x</p>", **kwargs)
            self.assertNotIn("<aside", h)
            self.assertNotIn('class="layout"', h)

    def test_liens_vers_des_pages_existantes(self):
        docs = Path(__file__).resolve().parent.parent / "docs"
        for links in core.GAME_LINKS.values():
            for _, url in links:
                self.assertTrue((docs / url.split("#")[0].strip("/") / "index.html").exists(), url)


class TrustPagesTest(unittest.TestCase):
    def test_probabilites(self):
        o = evergreen.lottery_odds()
        self.assertEqual(o["loto_jackpot"], 19_068_840)
        self.assertEqual(o["loto_any"], 6)
        self.assertEqual(o["em_jackpot"], 139_838_160)
        self.assertEqual(o["em_any"], 13)
        self.assertLess(o["keno_return_max"], 1)

    def test_pages_generees(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(evergreen, "DOCS_DIR", Path(d)):
            evergreen.generate_site_pages()
            pages = {p: (Path(d) / p / "index.html").read_text(encoding="utf-8")
                     for p in ("a-propos", "jeu-responsable", "mentions-legales")}
            self.assertTrue((Path(d) / "404.html").exists())
        for path, h in pages.items():
            self.assertIn(f'<link rel="canonical" href="{core.SITE_URL}/{path}/">', h)
            self.assertNotIn("noindex", h)
            self.assertEqual(h.count("<h1"), 1)
        self.assertIn('id="methode"', pages["a-propos"])
        self.assertIn('"publishingPrinciples"', pages["a-propos"])
        self.assertIn('"FAQPage"', pages["jeu-responsable"])
        self.assertIn("19\u202f068\u202f840", pages["jeu-responsable"])
        self.assertIn("GitHub, Inc.", pages["mentions-legales"])


class Page404Test(unittest.TestCase):
    def test_noindex_sans_audience(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(evergreen, "DOCS_DIR", Path(d)):
            evergreen.generate_404_page()
            h = (Path(d) / "404.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex">', h)
        self.assertNotIn("goatcounter", h)
        self.assertIn("<h1>Page introuvable</h1>", h)


if __name__ == "__main__":
    unittest.main()
