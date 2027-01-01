"""Tests de la publicité AdSense et du consentement : core.page_shell, ads.txt, page données personnelles.

Lancement : venv/bin/python3 -m unittest tests.test_ads
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import core
from games import evergreen

HEAD = "  <title>Titre de test</title>"
CLIENT = "ca-pub-1234567890123456"
SLOTS = {"contenu": "111", "bas": "222", "colonne": "333", "haut": "444"}

# Corps type d'une page de jeu de mots : la solution est dans la 2e carte.
WORD_BODY = """<article>
    <div class="card">
      <h2>Indice : première lettre</h2>
      <div class="solution-box"><div class="sutom-grid"><span>M</span></div></div>
    </div>
    <div class="card">
      <h2>La solution</h2>
      <div class="solution-box">
        <span class="solution-word">MOT</span>
      </div>
    </div>
    <div class="card faq-card">
      <h2>Questions fréquentes</h2>
    </div>
</article>"""

TICKET_BODY = """<article>
    <div class="card">
      <h2>Tirage</h2>
    </div>
    <div class="card ticket">
      <div class="ticket-stub"><span>Loto</span></div>
      <div class="ticket-body"><p>1 2 3</p></div>
    </div>
    <div class="card" id="verifier">
      <h2>Vérifiez votre grille</h2>
    </div>
</article>"""


def _shell(**kw):
    kw.setdefault("head", HEAD)
    kw.setdefault("h1", "Titre")
    kw.setdefault("body", WORD_BODY)
    return core.page_shell(**kw)


def _enabled(client=CLIENT, slots=None, ga4=""):
    return mock.patch.multiple(core, ADSENSE_CLIENT=client, ADSENSE_SLOTS=dict(slots or SLOTS), GA4_ID=ga4)


class AdsOffTest(unittest.TestCase):
    """Identifiant éditeur vide : la publicité est entièrement éteinte."""

    def setUp(self):
        patcher = mock.patch.multiple(core, ADSENSE_CLIENT="", GA4_ID="")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_aucune_balise_ni_emplacement(self):
        h = _shell(game="cemantix")
        for marker in ("adsbygoogle", "googlefc", "ad-slot", "Gérer les cookies", "googletagmanager"):
            self.assertNotIn(marker, h)

    def test_pas_d_ads_txt(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(evergreen, "DOCS_DIR", Path(tmp)):
            evergreen.generate_ads_txt()
            self.assertFalse((Path(tmp) / "ads.txt").exists())

    def test_page_donnees_personnelles_sans_cookie(self):
        body = evergreen._privacy_body()
        self.assertIn("ne dépose aucun cookie", body)
        self.assertNotIn("AdSense", body)


class AdsOnTest(unittest.TestCase):
    def test_page_de_jeu_complete(self):
        with _enabled():
            h = _shell(game="cemantix")
        head = h[:h.index("</head>")]
        self.assertIn(f"adsbygoogle.js?client={CLIENT}", head)
        self.assertIn("googlefc.callbackQueue=googlefc.callbackQueue||[]", head)
        # file d'attente googlefc créée avant le script AdSense
        self.assertLess(head.index("googlefc.callbackQueue"), head.index("adsbygoogle.js"))
        for slot in SLOTS.values():
            self.assertEqual(h.count(f'data-ad-slot="{slot}"'), 1)
        self.assertEqual(h.count('<p class="ad-label">Publicité</p>'), len(SLOTS))
        self.assertIn(core.ADS_LOADER_SCRIPT, h)
        self.assertIn("Gérer les cookies", h[h.index("<footer"):])
        self.assertNotIn("googletagmanager", h)

    def test_emplacement_contenu_apres_la_carte_solution(self):
        with _enabled():
            h = _shell(game="sutom")
        main = h[h.index('<div class="content">'):h.index("</main>")]
        ad = main.index('data-ad-slot="111"')
        self.assertLess(main.index('class="solution-word"'), ad)
        self.assertLess(ad, main.index('class="card faq-card"'))
        # pas avant la solution (Sutom/Tusmo : la grille « première lettre » est aussi une solution-box)
        self.assertLess(main.index("Indice : première lettre"), main.index("<h2>La solution</h2>"))
        self.assertLess(main.index("<h2>La solution</h2>"), ad)
        # l'emplacement n'est pas dans la carte de la solution : entre les deux, on ferme
        # le bloc solution-box puis la carte elle-même
        between = main[main.index('class="solution-word"'):main.index('<div class="ad-slot ad-slot--contenu"')]
        self.assertEqual(between.count("</div>") - between.count("<div"), 2)

    def test_emplacement_bas_et_colonne(self):
        with _enabled():
            h = _shell(game="cemantix")
        content = h[h.index('<div class="content">'):h.index("<aside")]
        aside = h[h.index("<aside"):h.index("</aside>")]
        self.assertIn('data-ad-slot="222"', content)
        self.assertGreater(content.index('data-ad-slot="222"'), content.index("</article>"))
        self.assertIn('data-ad-slot="333"', aside)
        self.assertIn("width:300px;height:600px", aside)
        # en haut de la colonne, avant les liens du jeu
        self.assertLess(aside.index('data-ad-slot="333"'), aside.index("aside-links"))

    def test_emplacement_haut_entre_l_introduction_et_les_indices(self):
        intro = '<div class="card"><h2>Introduction</h2><div><p>Texte</p></div></div>'
        with _enabled():
            h = _shell(game="cemantix", body=WORD_BODY.replace("<article>", f"<article>\n{intro}"))
        main = h[h.index('<div class="content">'):h.index("</main>")]
        ad = main.index('<div class="ad-slot ad-slot--haut">')
        # la page s'ouvre sur du contenu : l'introduction entière précède toute annonce
        self.assertEqual(main.index('class="ad-slot'), ad + len("<div "))
        self.assertLess(main.index(intro) + len(intro), ad + 1)
        self.assertLess(ad, main.index("Indice : première lettre"))
        self.assertLess(ad, main.index('class="solution-word"'))
        # plus de repère fléché à côté de l'annonce
        self.assertNotIn("scroll-cue", h)
        self.assertNotIn("↓", main)

    def test_pas_d_emplacement_haut_si_la_premiere_carte_donne_la_solution(self):
        body = '<article><div class="card"><span class="solution-word">MOT</span></div></article>'
        with _enabled():
            h = _shell(game="cemantix", body=body)
        self.assertIn('data-ad-slot="111"', h)
        self.assertNotIn('data-ad-slot="444"', h)

    def test_ticket_de_loterie(self):
        with _enabled():
            h = _shell(game="loto", body=TICKET_BODY)
        main = h[h.index('<div class="content">'):h.index("</main>")]
        ad = main.index('data-ad-slot="111"')
        self.assertLess(main.index('class="ticket-body"'), ad)
        self.assertLess(ad, main.index('id="verifier"'))
        self.assertNotIn('data-ad-slot="444"', h)  # « haut » : jeux de mots seulement
        self.assertNotIn("scroll-cue", h)

    def test_sans_repere_pas_d_emplacement_contenu(self):
        with _enabled():
            h = _shell(game="loto", body="<article><div class=\"card\"><h2>Stats</h2></div></article>")
        self.assertNotIn('data-ad-slot="111"', h)
        self.assertIn('data-ad-slot="222"', h)

    def test_wordle_sans_publicite(self):
        with _enabled():
            h = _shell(game="wordle")
        for marker in ("adsbygoogle", "googlefc", "ad-slot", "Gérer les cookies"):
            self.assertNotIn(marker, h)

    def test_page_non_comptee_sans_publicite(self):
        with _enabled():
            h = _shell(game="cemantix", analytics=False)
        self.assertNotIn("adsbygoogle", h)
        self.assertNotIn("Gérer les cookies", h)

    def test_desactivation_explicite(self):
        with _enabled():
            h = _shell(game="cemantix", ads=False)
        self.assertNotIn("adsbygoogle", h)

    def test_page_du_site_balise_sans_emplacement(self):
        with _enabled():
            h = _shell(game=None, body="<article><p>À propos</p></article>")
        self.assertIn("adsbygoogle.js", h)
        self.assertIn("Gérer les cookies", h)
        self.assertNotIn("ad-slot", h)
        self.assertNotIn(core.ADS_LOADER_SCRIPT, h)

    def test_emplacements_non_configures(self):
        with _enabled(slots=dict.fromkeys(SLOTS, "")):
            h = _shell(game="cemantix")
        self.assertIn("adsbygoogle.js", h)
        self.assertNotIn("ad-slot", h)
        self.assertNotIn(core.ADS_LOADER_SCRIPT, h)

    def test_google_analytics_apres_consentement(self):
        with _enabled(ga4="G-TEST123"):
            h = _shell(game="cemantix")
        head = h[:h.index("</head>")]
        self.assertIn("CONSENT_MODE_DATA_READY", head)
        self.assertIn("gtag/js?id=G-TEST123", head)
        # gtag.js n'est pas chargé directement : seulement depuis le rappel de consentement
        self.assertNotIn('<script async src="https://www.googletagmanager.com', head)

    def test_ads_txt(self):
        with _enabled(), tempfile.TemporaryDirectory() as tmp, mock.patch.object(evergreen, "DOCS_DIR", Path(tmp)):
            evergreen.generate_ads_txt()
            self.assertEqual((Path(tmp) / "ads.txt").read_text(),
                             "google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0\n")

    def test_page_donnees_personnelles_avec_publicite(self):
        with _enabled(ga4="G-TEST123"):
            body = evergreen._privacy_body()
        self.assertIn("Google AdSense", body)
        self.assertIn("showRevocationMessage", body)
        self.assertIn("Google Analytics", body)
        self.assertNotIn("ne dépose aucun cookie", body)


if __name__ == "__main__":
    unittest.main()
