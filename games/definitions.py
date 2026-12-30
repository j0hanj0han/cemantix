"""
games/definitions.py — Choix de la bonne définition d'un mot Cémantix.

Le Wiktionnaire classe les sens par ordre historique : le premier est souvent rare ou vieilli
(« cynique : qui a rapport au chien », « crucial : qui est en forme de croix »). Cémantix, lui,
donne les mots les plus proches de la solution. On part donc du premier sens encore en usage, et
on n'en change que si un autre ressemble nettement plus à ces mots (modèle word2vec du solveur).

Une définition qui contient un mot de la même famille (« Action d'enregistrer ») trahit la
réponse : elle est évitée s'il ne resterait rien d'utile une fois ces mots masqués.

Un mot-indice, lui, est affiché en clair : sa définition peut reprendre sa famille (« Qui a trait à
la communauté »), mais on évite les sens qui nomment la solution.
"""

import re
from collections.abc import Iterable
from typing import NamedTuple

from core import _clean_wikitext, _page_wikitext, _strip_accents, fetch_definition

# Sections du Wiktionnaire qui ne décrivent pas un mot commun
_SKIPPED_SECTIONS = ("flexion", "nom propre", "nom de famille", "prénom", "locution")
_SECTION_RE = re.compile(
    r"\{\{S\|((?:nom|adjectif|verbe|adverbe|préposition|pronom|interjection|conjonction)[^}]*\|fr[^}]*)\}\}(.*?)"
    r"(?=\n=+\s*\{\{S\||\Z)",
    re.S,
)
_DATED_RE = re.compile(
    r"\{\{(?:très rare|rare|vieilli|vx|désuet|désuète|archaï\w+|obsolète|ancien\w*|moyen français|"
    r"term\|[^}]*(?:siècle|ancien|vieux)[^}]*)[|}]",
    re.IGNORECASE,
)
_SPECIAL_RE = re.compile(r"\{\{(?:lexique|term|région|argot)\|", re.IGNORECASE)
_WORD_RE = re.compile(r"[^\W\d_]+")
_EMPTY_WORDS = frozenset(
    "action acte fait celui celle ceux chose choses état manière façon ensemble personne partie relatif "
    "relative relatifs qui que quoi dont dans pour par avec sans une des les ses son sur est sont être "
    "avoir aux leur leurs cette ces plus moins tout toute tous très même ainsi comme elle ils propre "
    "quelque quelqu chez entre lors lui soit faire peut résultat caractère qualité appartient "
    "rapport particulier extension analogie métonymie".split()
)

# Réglés sur les 291 mots de mars à décembre 2026
_MIN_GAIN = 0.22           # avance minimale (cosinus) pour quitter le premier sens…
_MIN_GAIN_FALLBACK = 0.15  # … ou le suivant, quand le premier est vieilli ou trahit la réponse
_MIN_GAIN_HINT = 0.25      # mots-indices (réglé sur 497 d'entre eux) : en cas de doute, garder le premier sens
_SPECIAL_PENALTY = 0.08    # sens propre à un métier ou à une région
_RANK_PENALTY = 0.01       # à égalité, l'ordre du Wiktionnaire l'emporte


class Sense(NamedTuple):
    text: str
    dated: bool = False      # rare, vieilli
    special: bool = False    # réservé à un domaine (marine, chasse…) ou à une région


def fr_senses(wikitext: str) -> list[Sense]:
    """Toutes les définitions de la section française, dans l'ordre de la page."""
    m = re.search(r"==\s*\{\{langue\|fr\}\}\s*==", wikitext)
    if not m:
        return []
    rest = wikitext[m.end():]
    nxt = re.search(r"\n==\s*\{\{langue\|", rest)
    rest = rest[:nxt.start()] if nxt else rest
    senses = []
    for section, body in _SECTION_RE.findall(rest):
        if any(skip in section for skip in _SKIPPED_SECTIONS):
            continue
        for line in body.splitlines():
            if not re.match(r"#+\s*[^*:#\s]", line):      # ni exemple (#*), ni suite (#:)
                continue
            text = _clean_wikitext(line.lstrip("#")).strip(" ;:")
            text = re.sub(r"^\[[^\]]*\]\s*", "", text)       # « [Postposé] Qui est propre à… »
            if len(text.strip(" .")) >= 4:                   # « Aussi. » suffit, « . » non
                senses.append(Sense(text if text.endswith((".", "…")) else text + ".",
                                    bool(_DATED_RE.search(line)), bool(_SPECIAL_RE.search(line))))
    return senses


def same_word(word: str, token: str) -> bool:
    """`token` est-il `word`, à un accord près ?"""
    a, b = _strip_accents(word.lower()), _strip_accents(token.lower())
    return b in (a, a + "s", a + "x", a + "e", a + "es")


def same_family(word: str, token: str) -> bool:
    """Le mot `token` est-il de la famille de `word` (enregistrement / enregistrer) ?"""
    if same_word(word, token):
        return True
    a, b = _strip_accents(word.lower()), _strip_accents(token.lower())
    common = 0
    for x, y in zip(a, b):
        if x != y:
            break
        common += 1
    return common >= max(4, (len(a) + 1) // 2) and len(b) - common <= 6


def mask_family(word: str, text: str) -> str:
    """Remplace par ___ le mot et ceux de sa famille."""
    return _WORD_RE.sub(lambda m: "___" if same_family(word, m.group(0)) else m.group(0), text)


def _content_words(text: str) -> list[str]:
    return [t for t in (w.lower() for w in _WORD_RE.findall(text)) if len(t) >= 3 and t not in _EMPTY_WORDS]


def is_useful_hint(word: str, definition: str) -> bool:
    """Une fois la famille du mot masquée, reste-t-il de quoi aider (« Action de ___ » : non) ?"""
    text = re.sub(r"\([^)]*\)", " ", definition)
    return bool(_content_words(mask_family(word, text).replace("___", " ")))


def _mean_vector(words: Iterable[str], model):
    import numpy as np   # absent de GitHub Actions, qui ne fait que régénérer le HTML

    vectors = []
    for w in words:
        if w in model:
            v = np.asarray(model[w], dtype=np.float32)
            norm = float(np.linalg.norm(v))
            if norm:
                vectors.append(v / norm)
    if not vectors:
        return None
    mean = np.mean(vectors, axis=0)
    norm = float(np.linalg.norm(mean))
    return mean / norm if norm else None


def pick_definition(word: str, senses: list[Sense], neighbors: Iterable[str], model, hint_for: str = "") -> str:
    """
    Le premier sens en usage, sauf si un autre colle nettement mieux aux mots les plus proches.
    `hint_for` : la solution du jour, quand `word` est un mot-indice.
    """
    if not senses:
        return ""
    current = [s for s in senses if not s.dated] or senses
    if hint_for:
        candidates = [s for s in current if mask_family(hint_for, s.text) == s.text] or current
        ignored, min_gain = same_word, _MIN_GAIN_HINT
    else:
        candidates = [s for s in current if is_useful_hint(word, s.text)] or current
        ignored, min_gain = same_family, _MIN_GAIN
    default = candidates[0]
    if default is not senses[0]:       # premier sens écarté : le suivant ne doit pas être un sens de métier
        default, min_gain = next((s for s in candidates if not s.special), default), _MIN_GAIN_FALLBACK
    if model is None:
        return default.text
    target = _mean_vector((n for n in neighbors if not ignored(word, n)), model)
    if target is None:
        return default.text

    def score(sense: Sense) -> float:
        tokens = [t for t in _content_words(sense.text) if not ignored(word, t)]
        vector = _mean_vector(tokens, model)
        likeness = 0.0
        if vector is not None:
            # une définition de deux mots ressemble vite à n'importe quoi : on la tempère
            likeness = float(vector @ target) * len(tokens) / (len(tokens) + 1)
        return likeness - _SPECIAL_PENALTY * sense.special - _RANK_PENALTY * candidates.index(sense)

    best = max(candidates, key=score)
    return best.text if score(best) - score(default) >= min_gain else default.text


def usual_neighbors(word: str, model, count: int = 20) -> list[str]:
    """Les mots les plus proches de `word` dans le modèle local, qui reflètent son sens courant."""
    if model is None or word not in model:
        return []
    return [w for w, _ in model.most_similar(word, topn=count)]


def fetch_best_definition(word: str, neighbors: Iterable[str], model=None, hint_for: str = "") -> str:
    """Définition du sens visé par Cémantix ; à défaut, première définition trouvée."""
    try:
        wikitext = _page_wikitext(word)
        definition = pick_definition(word, fr_senses(wikitext), neighbors, model, hint_for) if wikitext else ""
    except Exception as e:
        print(f"   ⚠ Choix de la définition : {e}")
        definition = ""
    return definition[:300] if definition else fetch_definition(word)
