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
    nature: str = ""         # « nom masculin », « adjectif », « verbe »…
    example: str = ""        # phrase d'exemple qui contient le mot


def _nature(section: str, body: str) -> str:
    """Nature du mot d'après l'en-tête de section, avec le genre pour un nom."""
    kind = section.split("|")[0].strip().removesuffix(" commun")
    if kind != "nom":
        return kind
    headword = next((line for line in body.splitlines() if line.startswith("'''")), "")
    gender = re.search(r"\{\{(m|f)(?:\|[^}]*)?\}\}", headword)
    return {"m": "nom masculin", "f": "nom féminin"}[gender.group(1)] if gender else "nom"


def _example(line: str) -> str:
    """Texte d'une ligne d'exemple « #* … », ou "" si elle cite un auteur ou ne tient pas en une phrase."""
    if re.search(r"source|\{\{réf|\{\{R\|", line, re.IGNORECASE):
        return ""
    m = re.search(r"\{\{exemple\s*\|(.*)\}\}\s*$", line, re.IGNORECASE)
    if m:
        fields = [f.strip() for f in re.split(r"\|(?![^\[]*\]\])(?![^{]*\}\})", m.group(1))]
        line = next((f for f in fields if f and not re.match(r"\w+\s*=", f)), "")
    text = _clean_wikitext(line.lstrip("#*")).strip()
    return text if 30 <= len(text) <= 160 and not re.search(r"[{}\[\]|=]", text) else ""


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
        nature = _nature(section, body)
        for line in body.splitlines():
            if re.match(r"#+\*", line):                      # exemple du sens qui précède
                if senses and senses[-1].nature == nature and not senses[-1].example:
                    senses[-1] = senses[-1]._replace(example=_example(line))
                continue
            if not re.match(r"#+\s*[^*:#\s]", line):          # ni suite (#:)
                continue
            text = _clean_wikitext(line.lstrip("#")).strip(" ;:")
            text = re.sub(r"^\[[^\]]*\]\s*", "", text)       # « [Postposé] Qui est propre à… »
            if len(text.strip(" .")) >= 4:                   # « Aussi. » suffit, « . » non
                senses.append(Sense(text if text.endswith((".", "…")) else text + ".",
                                    bool(_DATED_RE.search(line)), bool(_SPECIAL_RE.search(line)), nature))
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


def natures(senses: list[Sense]) -> str:
    """Nature du mot (« adjectif », « adjectif ou nom masculin »), "" au-delà de deux possibilités.

    On n'affiche jamais une seule nature quand le mot en a deux : elle égarerait le joueur."""
    kinds = list(dict.fromkeys(s.nature for s in senses if s.nature and not s.dated))
    if len(kinds) > 1 and all(k.startswith("nom") for k in kinds):
        return "nom"
    return " ou ".join(kinds) if len(kinds) <= 2 else ""


def betrays(word: str, candidate: str) -> bool:
    """Version large de `same_family`, pour choisir des mots-indices : écarter un mot de trop
    ne coûte rien, en laisser passer un donne la réponse (aptitude pour apte, décrédibiliser
    pour crédibilité)."""
    a, b = _strip_accents(word.lower()), _strip_accents(candidate.lower())
    if a in b or (len(a) >= 6 and a[:5] in b):
        return True
    common = 0
    for x, y in zip(a, b):
        if x != y:
            break
        common += 1
    return common >= 3 and common >= 0.4 * min(len(a), len(b))


def closest_words(word: str, nearby_top: list[dict], count: int = 3, min_percentile: int = 980) -> list[str]:
    """Les mots les plus proches de la solution qui ne la trahissent pas, du moins au plus proche.

    Écarte la solution, sa famille (cynisme pour cynique) et ses composés (sous-continent)."""
    kept: list[str] = []
    for item in sorted(nearby_top, key=lambda x: x["percentile"], reverse=True):
        if item["percentile"] < min_percentile or len(kept) == count:
            break
        candidate = item["word"]
        if any(betrays(k, candidate) for k in (word, *kept)):
            continue
        kept.append(candidate)
    return kept[::-1]


def gap_sentence(word: str, example: str) -> str:
    """Phrase à trou tirée de l'exemple, ou "" si elle n'apprend rien ou ne contient pas le mot."""
    masked = mask_family(word, example)
    return masked if "___" in masked and len(_content_words(masked.replace("___", " "))) >= 2 else ""


def pick_sense(word: str, senses: list[Sense], neighbors: Iterable[str], model, hint_for: str = "") -> Sense | None:
    """
    Le premier sens en usage, sauf si un autre colle nettement mieux aux mots les plus proches.
    `hint_for` : la solution du jour, quand `word` est un mot-indice.
    """
    if not senses:
        return None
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
        return default
    target = _mean_vector((n for n in neighbors if not ignored(word, n)), model)
    if target is None:
        return default

    def score(sense: Sense) -> float:
        tokens = [t for t in _content_words(sense.text) if not ignored(word, t)]
        vector = _mean_vector(tokens, model)
        likeness = 0.0
        if vector is not None:
            # une définition de deux mots ressemble vite à n'importe quoi : on la tempère
            likeness = float(vector @ target) * len(tokens) / (len(tokens) + 1)
        return likeness - _SPECIAL_PENALTY * sense.special - _RANK_PENALTY * candidates.index(sense)

    best = max(candidates, key=score)
    return best if score(best) - score(default) >= min_gain else default


def usual_neighbors(word: str, model, count: int = 20) -> list[str]:
    """Les mots les plus proches de `word` dans le modèle local, qui reflètent son sens courant."""
    if model is None or word not in model:
        return []
    return [w for w, _ in model.most_similar(word, topn=count)]


def fetch_best_sense(word: str, neighbors: Iterable[str], model=None, hint_for: str = "") -> Sense:
    """Sens visé par Cémantix (définition, nature, exemple) ; à défaut, première définition trouvée."""
    sense = None
    try:
        senses = fr_senses(_page_wikitext(word) or "")
        sense = pick_sense(word, senses, neighbors, model, hint_for)
        sense = sense and sense._replace(nature=natures(senses))
    except Exception as e:
        print(f"   ⚠ Choix de la définition : {e}")
    return sense._replace(text=sense.text[:300]) if sense else Sense(fetch_definition(word))
