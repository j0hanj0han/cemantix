"""Tests du choix de définition Cémantix et du masquage de la famille du mot.

Lancement : venv/bin/python3 -m unittest tests.test_definitions
"""

import unittest
from datetime import date
from unittest import mock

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

    def test_short_synonym_is_a_definition(self):
        wt = "== {{langue|fr}} ==\n=== {{S|adverbe|fr}} ===\n# [[aussi|Aussi]].\n# {{term|absent}}.\n# D’une façon similaire."
        self.assertEqual([s.text for s in df.fr_senses(wt)], ["Aussi.", "D’une façon similaire."])


class HintWordTests(unittest.TestCase):
    """Les mots-indices sont affichés en clair : seule la solution du jour est à protéger."""

    def test_usual_sense_wins(self):
        senses = df.fr_senses(CRUCIAL)
        self.assertEqual(df.pick_definition("crucial", senses, ["essentiel", "primordial"], MODEL, hint_for="technologique"),
                         "Qui est très important, décisif.")
        self.assertEqual(df.pick_definition("crucial", senses, [], None, hint_for="technologique"),
                         "Qui est en forme de croix.")

    def test_own_family_is_allowed(self):
        senses = [df.Sense("Qui a trait à la communauté."), df.Sense("Relatif à l’Union européenne.")]
        self.assertEqual(df.pick_definition("communautaire", senses, [], None, hint_for="technologique"), senses[0].text)

    def test_sense_naming_the_solution_is_avoided(self):
        senses = [df.Sense("Conversation virtuelle."), df.Sense("Discussion en ligne.")]
        self.assertEqual(df.pick_definition("tchat", senses, [], None, hint_for="virtuel"), senses[1].text)
        self.assertEqual(df.pick_definition("tchat", senses[:1], [], None, hint_for="virtuel"), senses[0].text)

    def test_usual_neighbors(self):
        model = mock.MagicMock()
        model.__contains__.side_effect = lambda w: w == "crucial"
        model.most_similar.return_value = [("décisif", 0.8), ("important", 0.7)]
        self.assertEqual(df.usual_neighbors("crucial", model), ["décisif", "important"])
        self.assertEqual(df.usual_neighbors("inconnu", model), [])
        self.assertEqual(df.usual_neighbors("crucial", None), [])

    def test_enrich_hints_keeps_known_definitions(self):
        hints = {"level1": [{"word": "a", "definition": "Déjà là."}], "level2": [{"word": "crucial"}], "level3": ["ancien"]}
        with mock.patch.object(df, "_page_wikitext", return_value=CRUCIAL) as page:
            cx.enrich_hints_with_definitions(hints, "technologique")
        page.assert_called_once_with("crucial")
        self.assertEqual(hints["level1"][0]["definition"], "Déjà là.")
        self.assertEqual(hints["level2"][0]["definition"], "Qui est en forme de croix.")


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
