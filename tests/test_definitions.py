"""Tests du choix de définition Cémantix et du masquage de la famille du mot.

Lancement : venv/bin/python3 -m unittest tests.test_definitions
"""

import unittest
from datetime import date

from core import _clean_wikitext
from games import cemantix as cx
from games import definitions as df
from tests.test_pedantix import FakeModel

CRUCIAL = """== {{langue|fr}} ==
=== {{S|étymologie}} ===
: Du latin ''crux''.

=== {{S|adjectif|fr}} ===
'''crucial'''
# {{lexique|chirurgie|fr}} Qui est en forme de [[croix]].
#* ''Une incision cruciale.''
# Qui est très [[important]], décisif.

=== {{S|adjectif|fr|flexion}} ===
# ''Forme fléchie à ignorer de'' crucial.

== {{langue|en}} ==
=== {{S|adjectif|en}} ===
# Crucial in English.
"""

MODEL = FakeModel({
    "forme": [1, 0, 0.1], "croix": [1, 0.1, 0], "important": [0, 1, 0], "décisif": [0, 1, 0.1],
    "essentiel": [0, 1, 0.05], "primordial": [0.1, 1, 0],
})


class SensesTests(unittest.TestCase):
    def test_only_french_definitions(self):
        senses = df.fr_senses(CRUCIAL)
        self.assertEqual([s.text for s in senses],
                         ["Qui est en forme de croix.", "Qui est très important, décisif."])
        self.assertEqual([s.special for s in senses], [True, False])

    def test_no_french_section(self):
        self.assertEqual(df.fr_senses("== {{langue|en}} ==\n# Hello world."), [])

    def test_dated_label(self):
        wt = "== {{langue|fr}} ==\n=== {{S|adjectif|fr}} ===\n# {{rare|fr}} Qui a rapport au chien.\n# Désabusé, moqueur."
        self.assertEqual([s.dated for s in df.fr_senses(wt)], [True, False])


class PickTests(unittest.TestCase):
    def test_neighbors_choose_the_sense(self):
        senses = df.fr_senses(CRUCIAL)
        self.assertEqual(df.pick_definition("crucial", senses, ["essentiel", "primordial"], MODEL),
                         "Qui est très important, décisif.")

    def test_first_sense_kept_without_clear_winner(self):
        senses = df.fr_senses(CRUCIAL)
        self.assertEqual(df.pick_definition("crucial", senses, ["croix"], MODEL), senses[0].text)
        self.assertEqual(df.pick_definition("crucial", senses, ["inconnu"], MODEL), senses[0].text)
        self.assertEqual(df.pick_definition("crucial", senses, ["essentiel"], None), senses[0].text)

    def test_dated_and_useless_senses_skipped(self):
        senses = [df.Sense("Qui a rapport au chien.", dated=True), df.Sense("Désabusé, moqueur.")]
        self.assertEqual(df.pick_definition("cynique", senses, [], None), "Désabusé, moqueur.")
        senses = [df.Sense("Action de dérouler."), df.Sense("Terme de marine.", special=True),
                  df.Sense("Évolution d'un événement.")]
        self.assertEqual(df.pick_definition("déroulement", senses, [], None), "Évolution d'un événement.")

    def test_no_sense(self):
        self.assertEqual(df.pick_definition("x", [], ["y"], MODEL), "")


class MaskTests(unittest.TestCase):
    def test_family_is_masked(self):
        self.assertEqual(df.mask_family("enregistrement", "Action d’enregistrer un son."), "Action d’___ un son.")
        self.assertEqual(df.mask_family("continental", "Qui appartient à un continent."), "Qui appartient à un ___.")
        self.assertEqual(df.mask_family("crucial", "Qui est en forme de croix."), "Qui est en forme de croix.")
        self.assertEqual(df.mask_family("cap", "Des caps, un capitaine."), "Des ___, un capitaine.")

    def test_useless_hint(self):
        self.assertFalse(df.is_useful_hint("déroulement", "Action de dérouler."))
        self.assertTrue(df.is_useful_hint("crucial", "Qui est très important."))

    def test_day_page_never_leaks_the_family(self):
        card = cx._word_hints_card_html("enregistrement", "Action d’enregistrer une chanson.")
        self.assertIn("___", card)
        self.assertNotIn("enregistrer", card)
        self.assertNotIn("wh-def", cx._word_hints_card_html("déroulement", "Action de dérouler."))
        faq = str(cx._faq_items("enregistrement", 1, "1er janvier", "Action d’enregistrer une chanson.", is_index=True))
        self.assertNotIn("enregistrer", faq)

    def test_past_page_shows_the_definition(self):
        self.assertIn("dérouler", cx._word_hints_card_html("déroulement", "Action de dérouler.", reveal=True))


class CleanWikitextTests(unittest.TestCase):
    def test_image_and_note_removed(self):
        self.assertEqual(
            _clean_wikitext("Obscurité.[[Fichier:a.jpg|vignette|Femme à l’[[ombre]] (1)]]<ref>Note</ref>"), "Obscurité.")

    def test_text_templates_kept(self):
        self.assertEqual(_clean_wikitext("Mettre à l’envers ; {{lien|inverser|fr}}."), "Mettre à l’envers ; inverser.")


if __name__ == "__main__":
    unittest.main()
