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
