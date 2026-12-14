"""
games/evergreen.py — Pages informationnelles statiques (« evergreen »).

Contrairement aux pages jeux (solution/index/archive), ces pages ne changent pas
tous les jours — sauf `cemantix/statistiques`, recalculée depuis les archives à
chaque régénération. Elles couvrent les requêtes informationnelles (« comment
jouer à... », « meilleurs mots... ») que les pages solution ne captent pas.

Génère :
  docs/cemantix/comment-jouer/index.html
  docs/cemantix/astuces/index.html
  docs/cemantix/statistiques/index.html
  docs/sutom/comment-jouer/index.html
  docs/sutom/meilleurs-mots/index.html
  docs/tusmo/comment-jouer/index.html
  docs/tusmo/meilleurs-mots/index.html
  docs/a-propos/index.html, docs/jeu-responsable/index.html, docs/mentions-legales/index.html
  docs/404.html
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from math import comb
from html import escape as _html_escape
from pathlib import Path
from typing import Callable

import core
from core import SITE_URL, DOCS_DIR, atomic_write, render_page, page_shell, other_games_html, load_all_archives, faq_html, faq_jsonld


@dataclass
class EvergreenPage:
    path: str
    title: str
    description: str
    h1: str
    breadcrumb: list[tuple[str, str]]
    body_fn: Callable[[], str]
    faq: list[tuple[str, str]] = field(default_factory=list)
    og_type: str = "article"


# ── Cémantix — Comment jouer ──────────────────────────────────────────────────

def _cemantix_comment_jouer_body() -> str:
    return """    <div class="card">
      <h2>Les règles de Cémantix</h2>
      <p>
        <strong>Cémantix</strong> est un jeu de mots quotidien basé sur la proximité sémantique,
        disponible sur <a href="https://cemantix.certitudes.org" rel="noopener" target="_blank">cemantix.certitudes.org</a>.
        Chaque jour, un nouveau mot secret est à deviner.
      </p>
      <ol class="list">
        <li>Proposez un mot en français dans le champ de saisie.</li>
        <li>Le jeu affiche un <strong>score de température</strong> — la proximité sémantique entre
            votre proposition et la solution — de 0&#8201;% (aucun rapport) à 100&#8201;% (c'est le mot).</li>
        <li>Utilisez les mots déjà proposés comme indices : plus la température est élevée, plus vous
            vous rapprochez sémantiquement de la réponse.</li>
        <li>Il n'y a ni limite de tentatives, ni limite de temps.</li>
      </ol>
    </div>
    <div class="card">
      <h2>Qu'est-ce que la « proximité sémantique » ?</h2>
      <p>
        Cémantix utilise un modèle de <em>plongement lexical</em> (word embeddings) entraîné sur un
        large corpus de textes en français. Deux mots sont considérés proches s'ils apparaissent
        souvent dans des contextes similaires — par exemple « chien » et « chat » sont plus proches
        que « chien » et « voiture ». Le score affiché reflète cette proximité de sens, pas une
        ressemblance orthographique ou phonétique.
      </p>
      <p class="mt-3 fs-sm">
        Bloqué aujourd'hui ? Retrouvez la <a href="../">solution et les indices du jour</a> ou
        juste des <a href="../indice/">indices sans la solution</a>.
      </p>
    </div>"""


def _cemantix_astuces_body() -> str:
    return """    <div class="card">
      <h2>Meilleurs mots de départ</h2>
      <p>
        Pour maximiser vos chances dès les premières propositions, privilégiez des <strong>mots
        concrets et courants</strong> plutôt que des mots abstraits ou rares. Les noms d'objets,
        d'animaux, de lieux ou de professions couvrent souvent une large zone sémantique et donnent
        un premier signal utile.
      </p>
      <ul class="list">
        <li>Commencez par des mots très généraux (« chose », « personne », « temps »…) pour situer
            grossièrement le champ lexical de la solution.</li>
        <li>Affinez ensuite avec des mots concrets liés au meilleur score déjà obtenu.</li>
        <li>Évitez les mots trop rares ou trop techniques en début de partie : le modèle les
            représente moins précisément.</li>
      </ul>
    </div>
    <div class="card">
      <h2>Comprendre la stratégie de température</h2>
      <p>
        La progression n'est pas linéaire : passer de 10&#8201;% à 20&#8201;% est souvent plus facile
        que de passer de 80&#8201;% à 90&#8201;%. Une fois au-dessus de 50&#8201;%, essayez des
        synonymes ou des variantes proches du meilleur mot trouvé (singulier/pluriel, mots de la
        même famille) plutôt que d'explorer un nouveau champ lexical.
      </p>
    </div>"""


def _cemantix_statistiques_body() -> str:
    from games.cemantix import CEMANTIX_ARCHIVE
    entries = load_all_archives(CEMANTIX_ARCHIVE)
    words = [e["word"] for e in entries if e.get("word")]
    if not words:
        return '    <div class="card"><p>Statistiques indisponibles pour le moment.</p></div>'

    lengths = [len(w) for w in words]
    avg_len = sum(lengths) / len(lengths)
    initials = Counter(w[0].upper() for w in words)
    dist = Counter(lengths)
    longest = max(words, key=len)
    shortest = min(words, key=len)

    initials_rows = "\n            ".join(
        f"<tr><td>{_html_escape(letter)}</td><td>{count}</td></tr>"
        for letter, count in initials.most_common(8)
    )
    dist_rows = "\n            ".join(
        f"<tr><td>{n} lettres</td><td>{dist[n]}</td></tr>"
        for n in sorted(dist)
    )

    return f"""    <div class="card">
      <h2>Statistiques sur {len(words)} solutions Cémantix</h2>
      <p class="fs-sm muted mb-4">
        Calculées automatiquement à partir de toutes les archives disponibles.
      </p>
      <ul class="list">
        <li>Longueur moyenne des mots : <strong>{avg_len:.1f} lettres</strong></li>
        <li>Mot le plus long : <strong>{_html_escape(longest.upper())}</strong> ({len(longest)} lettres)</li>
        <li>Mot le plus court : <strong>{_html_escape(shortest.upper())}</strong> ({len(shortest)} lettres)</li>
      </ul>
    </div>
    <div class="card">
      <h2>Initiales les plus fréquentes</h2>
      <div class="scroll-x">
        <table class="nearby-table">
          <thead><tr><th>Lettre</th><th>Occurrences</th></tr></thead>
          <tbody>
            {initials_rows}
          </tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <h2>Distribution des longueurs de mots</h2>
      <div class="scroll-x">
        <table class="nearby-table">
          <thead><tr><th>Longueur</th><th>Nombre de mots</th></tr></thead>
          <tbody>
            {dist_rows}
          </tbody>
        </table>
      </div>
    </div>"""


def _sutom_comment_jouer_body() -> str:
    return """    <div class="card">
      <h2>Les règles de Sutom</h2>
      <p>
        <strong>Sutom</strong> est la version française du célèbre Wordle. Chaque jour, un mot
        secret est à deviner en <strong>6 tentatives maximum</strong>.
      </p>
      <ol class="list">
        <li>La première lettre du mot est révélée dès le départ.</li>
        <li>Proposez un mot complet ayant le bon nombre de lettres.</li>
        <li>Chaque lettre est coloriée : <strong>vert</strong> si elle est bien placée,
            <strong>orange</strong> si elle est dans le mot mais mal placée, <strong>gris</strong>
            si elle n'y est pas.</li>
        <li>Utilisez ces indices de couleur pour affiner vos propositions suivantes.</li>
      </ol>
      <p class="mt-3 fs-sm">
        Bloqué aujourd'hui ? Retrouvez la <a href="../">solution du Sutom du jour</a>.
      </p>
    </div>"""


def _sutom_meilleurs_mots_body() -> str:
    return """    <div class="card">
      <h2>Meilleurs mots de départ pour Sutom</h2>
      <p>
        Comme pour tout jeu de type Wordle, le meilleur premier mot est celui qui couvre un
        maximum de <strong>lettres fréquentes en français</strong> — voyelles courantes (A, E, I, O)
        et consonnes fréquentes (R, S, T, N, L).
      </p>
      <ul class="list">
        <li>Privilégiez un mot sans lettre répétée pour tester un maximum de lettres différentes.</li>
        <li>Un mot contenant 2 à 3 voyelles courantes maximise les chances de « toucher » une lettre
            bien placée dès le premier essai.</li>
        <li>Gardez en tête que la première lettre du mot est déjà donnée par Sutom — inutile de la
            re-tester dans votre stratégie de départ.</li>
      </ul>
      <p class="mt-3 fs-sm">
        Bloqué aujourd'hui ? Retrouvez la <a href="../">solution du Sutom du jour</a>.
      </p>
    </div>"""


def _tusmo_comment_jouer_body() -> str:
    return """    <div class="card">
      <h2>Les règles de Tusmo</h2>
      <p>
        <strong>Tusmo</strong> est un Wordle en français disponible sur
        <a href="https://www.tusmo.xyz" rel="noopener" target="_blank">tusmo.xyz</a>.
        Chaque jour à minuit, un nouveau mot secret est à deviner en <strong>6 essais maximum</strong>.
      </p>
      <ol class="list">
        <li>La première lettre du mot et son nombre de lettres sont révélés dès le départ.</li>
        <li>Proposez un mot français complet ayant le bon nombre de lettres ; un mot inconnu du
            dictionnaire est refusé sans vous coûter d'essai.</li>
        <li>Chaque lettre est colorée : <strong>bien placée</strong>, <strong>présente mais mal
            placée</strong>, ou <strong>absente</strong> du mot.</li>
        <li>Servez-vous de ces indices pour affiner vos propositions suivantes.</li>
      </ol>
    </div>
    <div class="card">
      <h2>Tusmo ou Sutom : quelle différence ?</h2>
      <p>
        Les deux jeux reposent sur le même principe (première lettre donnée, 6 essais), mais
        <strong>n'ont pas le même mot du jour</strong>. Sutom (sutom.nocle.fr) est le Wordle
        français d'origine ; Tusmo ajoute des modes supplémentaires : parties à la suite,
        multijoueur, défis entre amis et archives jouables des jours précédents.
      </p>
      <p class="mt-3 fs-sm">
        Bloqué aujourd'hui ? Retrouvez la <a href="../">solution du Tusmo du jour</a>,
        les <a href="../archive/">réponses des jours précédents</a> ou la
        <a href="../../sutom/">solution du Sutom du jour</a>.
      </p>
    </div>"""


def _tusmo_meilleurs_mots_body() -> str:
    """Conseils calculés sur les solutions Tusmo archivées : fréquence des lettres,
    longueurs, et mots de départ couvrant le plus de lettres fréquentes."""
    from games.sutom import SUTOM_ARCHIVE, VOWELS
    from games.tusmo import TUSMO_ARCHIVE
    words = [e["word"].upper() for e in load_all_archives(TUSMO_ARCHIVE) if e.get("word")]
    if not words:
        return '    <div class="card"><p>Statistiques indisponibles pour le moment.</p></div>'

    # Fréquence hors 1re lettre (déjà donnée par le jeu)
    freq = Counter(c for w in words for c in w[1:])
    total = sum(freq.values())
    top_letters = [l for l, _ in freq.most_common(10)]
    lengths = Counter(len(w) for w in words)

    # Mots de départ : mots validés (solutions Sutom/Tusmo) sans lettre répétée,
    # score = somme des fréquences des lettres distinctes après la 1re
    pool = {e["word"].upper() for e in load_all_archives(SUTOM_ARCHIVE) + load_all_archives(TUSMO_ARCHIVE)
            if e.get("word", "").isalpha()}

    def score(w: str) -> int:
        return sum(freq[c] for c in set(w[1:]))

    best_by_len = {}
    for n in sorted(lengths):
        candidates = sorted((w for w in pool if len(w) == n and len(set(w)) == n), key=lambda w: (-score(w), w))
        if candidates:
            best_by_len[n] = candidates[:5]

    letters_rows = "\n            ".join(
        f"<tr><td>{l}</td><td>{freq[l] * 100 / total:.1f}&#8201;%</td>"
        f"<td>{'voyelle' if l in VOWELS else 'consonne'}</td></tr>"
        for l in top_letters
    )
    length_rows = "\n            ".join(
        f"<tr><td>{n} lettres</td><td>{lengths[n]}</td><td>{lengths[n] * 100 / len(words):.0f}&#8201;%</td></tr>"
        for n in sorted(lengths)
    )
    start_rows = "\n            ".join(
        f"<tr><td>{n} lettres</td><td>{', '.join(_html_escape(w) for w in ws)}</td></tr>"
        for n, ws in best_by_len.items()
    )
    return f"""    <div class="card">
      <h2>Les lettres les plus fréquentes dans les mots Tusmo</h2>
      <p>
        Calculé sur <strong>{len(words)} solutions Tusmo</strong> archivées (hors première lettre,
        déjà donnée par le jeu). Un bon premier mot teste un maximum de ces lettres :
        <strong>{", ".join(top_letters[:6])}</strong>.
      </p>
      <div class="scroll-x">
        <table class="nearby-table">
          <thead><tr><th>Lettre</th><th>Fréquence</th><th>Type</th></tr></thead>
          <tbody>
            {letters_rows}
          </tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <h2>Meilleurs mots de départ selon la longueur</h2>
      <p class="fs-sm muted mb-4">
        Mots sans lettre répétée qui couvrent le plus de lettres fréquentes. Adaptez selon la
        première lettre imposée du jour.
      </p>
      <div class="scroll-x">
        <table class="nearby-table">
          <thead><tr><th>Longueur</th><th>Mots conseillés</th></tr></thead>
          <tbody>
            {start_rows}
          </tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <h2>Longueur des mots Tusmo</h2>
      <div class="scroll-x">
        <table class="nearby-table">
          <thead><tr><th>Longueur</th><th>Nombre de mots</th><th>Part</th></tr></thead>
          <tbody>
            {length_rows}
          </tbody>
        </table>
      </div>
      <ul class="list mt-3">
        <li>Beaucoup de solutions sont des <strong>formes accordées</strong> (pluriels en -S,
            féminins en -EE, -ES) : pensez-y quand le mot finit par une voyelle.</li>
        <li>Ne rejouez pas une lettre déjà marquée absente : chaque essai doit tester du nouveau.</li>
      </ul>
      <p class="mt-3 fs-sm">
        Bloqué aujourd'hui ? Retrouvez la <a href="../">solution du Tusmo du jour</a>.
      </p>
    </div>"""


PAGES: list[EvergreenPage] = [
    EvergreenPage(
        path="cemantix/comment-jouer",
        title="Comment jouer à Cémantix ? Règles du jeu",
        description="Les règles complètes de Cémantix : comment fonctionne le score de température et la proximité sémantique, stratégie de base pour deviner le mot du jour.",
        h1="Comment jouer à Cémantix ?",
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Cémantix", f"{SITE_URL}/cemantix/"), ("Comment jouer", f"{SITE_URL}/cemantix/comment-jouer/")],
        body_fn=_cemantix_comment_jouer_body,
        faq=[
            ("Qu'est-ce que Cémantix ?", "Cémantix est un jeu de mots quotidien où l'on devine un mot secret grâce à un score de proximité sémantique, calculé par un modèle de langage entraîné sur des textes en français."),
            ("Y a-t-il une limite de tentatives sur Cémantix ?", "Non, Cémantix n'impose ni limite de tentatives ni limite de temps : vous pouvez essayer autant de mots que vous le souhaitez."),
        ],
    ),
    EvergreenPage(
        path="cemantix/astuces",
        title="Astuces Cémantix : meilleurs mots de départ",
        description="Nos astuces pour progresser plus vite à Cémantix : quels mots de départ choisir et comment interpréter la stratégie de température.",
        h1="Astuces pour progresser à Cémantix",
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Cémantix", f"{SITE_URL}/cemantix/"), ("Astuces", f"{SITE_URL}/cemantix/astuces/")],
        body_fn=_cemantix_astuces_body,
        faq=[
            ("Quel est le meilleur mot pour commencer une partie de Cémantix ?", "Un mot concret et courant (objet, animal, lieu) donne généralement un premier signal sémantique plus utile qu'un mot abstrait ou rare."),
        ],
    ),
    EvergreenPage(
        path="cemantix/statistiques",
        title="Statistiques Cémantix : mots et lettres",
        description="Statistiques calculées sur toutes les solutions Cémantix passées : longueur moyenne des mots, initiales les plus fréquentes, mots les plus longs et les plus courts.",
        h1="Statistiques des solutions Cémantix",
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Cémantix", f"{SITE_URL}/cemantix/"), ("Statistiques", f"{SITE_URL}/cemantix/statistiques/")],
        body_fn=_cemantix_statistiques_body,
    ),
    EvergreenPage(
        path="sutom/comment-jouer",
        title="Comment jouer à Sutom ? Règles du jeu",
        description="Les règles complètes de Sutom, le Wordle français : code couleur des lettres, nombre de tentatives, conseils pour deviner le mot du jour.",
        h1="Comment jouer à Sutom ?",
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Sutom", f"{SITE_URL}/sutom/"), ("Comment jouer", f"{SITE_URL}/sutom/comment-jouer/")],
        body_fn=_sutom_comment_jouer_body,
        faq=[
            ("Combien de tentatives a-t-on à Sutom ?", "Sutom laisse 6 tentatives pour deviner le mot du jour, dont la première lettre est révélée dès le départ."),
        ],
    ),
    EvergreenPage(
        path="sutom/meilleurs-mots",
        title="Sutom : meilleurs mots de départ à essayer",
        description="Quels mots choisir pour bien démarrer une partie de Sutom : lettres fréquentes en français, voyelles à privilégier, erreurs à éviter.",
        h1="Meilleurs mots de départ pour Sutom",
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Sutom", f"{SITE_URL}/sutom/"), ("Meilleurs mots", f"{SITE_URL}/sutom/meilleurs-mots/")],
        body_fn=_sutom_meilleurs_mots_body,
    ),
    EvergreenPage(
        path="tusmo/comment-jouer",
        title="Comment jouer à Tusmo ? Règles et différences avec Sutom",
        description="Les règles de Tusmo, le Wordle français de tusmo.xyz : 6 essais, première lettre donnée, code couleur, et ce qui le distingue de Sutom.",
        h1="Comment jouer à Tusmo ?",
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Tusmo", f"{SITE_URL}/tusmo/"), ("Comment jouer", f"{SITE_URL}/tusmo/comment-jouer/")],
        body_fn=_tusmo_comment_jouer_body,
        faq=[
            ("Combien d'essais a-t-on à Tusmo ?", "Tusmo laisse 6 essais pour deviner le mot du jour, dont la première lettre et la longueur sont révélées dès le départ."),
            ("À quelle heure change le mot Tusmo ?", "Le mot Tusmo change chaque jour à minuit (heure de Paris)."),
            ("Tusmo et Sutom ont-ils le même mot ?", "Non : Tusmo et Sutom sont deux jeux distincts avec chacun leur propre mot du jour."),
        ],
    ),
    EvergreenPage(
        path="tusmo/meilleurs-mots",
        title="Tusmo : meilleurs mots de départ et lettres fréquentes",
        description="Les lettres les plus fréquentes dans les solutions Tusmo et les meilleurs mots de départ par longueur, calculés sur toutes les réponses archivées.",
        h1="Meilleurs mots de départ pour Tusmo",
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Tusmo", f"{SITE_URL}/tusmo/"), ("Meilleurs mots", f"{SITE_URL}/tusmo/meilleurs-mots/")],
        body_fn=_tusmo_meilleurs_mots_body,
    ),
]


def generate_evergreen(today: date) -> list[str]:
    """Génère toutes les pages evergreen. Retourne la liste des chemins écrits (relatifs à docs/)."""
    written = []
    for page in PAGES:
        canonical = f"{SITE_URL}/{page.path}/"
        extra_head = faq_jsonld(page.faq) if page.faq else ""
        body = page.body_fn()
        if page.faq:
            body += faq_html(page.faq, open_first=True)
        html = render_page(
            title=page.title,
            description=page.description,
            canonical=canonical,
            h1=page.h1,
            body_html=body,
            breadcrumb=page.breadcrumb,
            game=page.path.split("/")[0],
            og_type=page.og_type,
            extra_head=extra_head,
            footer_links=f'<a href="{"/".join(page.path.split("/")[:-1])}/">{page.breadcrumb[-2][0]}</a>',
        )
        out_dir = DOCS_DIR / page.path
        out_dir.mkdir(parents=True, exist_ok=True)
        atomic_write(out_dir / "index.html", html)
        written.append(f"docs/{page.path}/index.html")
    return written


# ── Pages de confiance : à propos et méthode, jeu responsable, mentions légales ──

_NNBSP = " "   # espace fine insécable (séparateur de milliers)


def _fr_int(n: int) -> str:
    return f"{n:,}".replace(",", _NNBSP)


def _fr_dec(x: float, digits: int = 2) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def _fr_years(years: float) -> str:
    """Durée arrondie lisible : « 122 000 ans », « 1,3 million d'années »."""
    if years >= 1_000_000:
        return f"{_fr_dec(years / 1_000_000, 1)} million{'s' if years >= 2_000_000 else ''} d'années"
    return f"{_fr_int(int(round(years, -3)))} ans"


# Organisation éditrice, avec ses principes de publication (page « À propos », section méthode).
PUBLISHING_PRINCIPLES_URL = f"{SITE_URL}/a-propos/#methode"
ORGANIZATION_JSONLD = {
    "@context": "https://schema.org",
    "@type": "Organization",
    "name": "Solutions du Jour",
    "url": f"{SITE_URL}/",
    "logo": f"{SITE_URL}/logo.png",
    "publishingPrinciples": PUBLISHING_PRINCIPLES_URL,
}

# (jeu, sources, méthode) — à tenir à jour quand une source change dans games/*.py.
_SOURCES = [
    ("Cémantix", "cemantix.certitudes.org",
     "Un programme propose des mots au jeu et suit la température renvoyée jusqu'au mot à 100&nbsp;%. "
     "Les mots proches affichés sont ceux que le jeu renvoie."),
    ("Pédantix", "pedantix.certitudes.org, Wikipédia",
     "Un programme propose des mots au jeu jusqu'à reconstituer le titre de l'article. "
     "Le résumé vient de Wikipédia."),
    ("Sutom", "sutom.nocle.fr",
     "Le mot du jour est lu dans le fichier que le jeu publie chaque jour."),
    ("Tusmo", "tusmo.xyz, Wiktionnaire",
     "Un programme joue la partie du jour jusqu'au bout, puis lit la réponse. "
     "La définition vient du Wiktionnaire."),
    ("Wordle", "nytimes.com, Wiktionnaire",
     "La réponse est lue sur le service du New York Times. La traduction vient du Wiktionnaire."),
    ("Loto", "FDJ (données ouvertes sur OpenDataSoft), reducmiz.com, tirage-gagnant.com",
     "Numéros et gains officiels de la FDJ. Le montant du jackpot et le nombre de gagnants "
     "sont complétés à partir de sites spécialisés."),
    ("EuroMillions", "euro-millions.com, FDJ, tirage-gagnant.com",
     "Résultats lus sur euro-millions.com. L'historique depuis 2004 vient des fichiers publiés par la FDJ, "
     "le prochain jackpot d'un site spécialisé."),
    ("Keno", "FDJ",
     "Numéros lus sur le service de résultats de la FDJ. Les gains sont calculés avec le barème officiel."),
]


def _about_body() -> str:
    rows = "\n".join(
        f"            <tr><td><strong>{game}</strong></td><td>{src}</td><td>{how}</td></tr>"
        for game, src, how in _SOURCES
    )
    return f"""    <div class="card">
      <h2>Qui publie ce site ?</h2>
      <p>
        <strong>Solutions du Jour</strong> est un site personnel, édité à titre non professionnel par un particulier.
        Il publie chaque jour les solutions et indices de <strong>Cémantix</strong>, <strong>Sutom</strong>,
        <strong>Tusmo</strong> et <strong>Pédantix</strong>, la réponse du <strong>Wordle</strong> avec sa traduction
        en français, ainsi que les <strong>résultats Loto, EuroMillions et Keno</strong>.
      </p>
      <p class="mt-3">
        Le site est gratuit et sans inscription. Il est financé par la publicité (Google AdSense), sauf les
        pages Wordle. Il ne vend rien et ne reçoit aucune rémunération des jeux présentés. Les cookies et
        vos choix sont détaillés sur la page <a href="/confidentialite/">Données personnelles et cookies</a>.
      </p>
    </div>
    <div class="card" id="methode">
      <h2>Comment les solutions sont obtenues</h2>
      <p>
        Tout est produit par des programmes, sans saisie à la main : chaque jeu est interrogé directement,
        ou ses résultats officiels sont téléchargés, puis les pages sont générées et mises en ligne.
      </p>
      <div class="scroll-x mt-3">
        <table class="data-table">
          <thead><tr><th>Jeu</th><th>Sources</th><th>Méthode</th></tr></thead>
          <tbody>
{rows}
          </tbody>
        </table>
      </div>
    </div>
    <div class="card">
      <h2>Heures de publication</h2>
      <p>Heures de Paris :</p>
      <ul class="list mt-2">
        <li><strong>Cémantix, Sutom, Tusmo et Wordle</strong> : chaque nuit, vers 0&nbsp;h&nbsp;20.</li>
        <li><strong>Pédantix</strong> : en début d'après-midi, car le jeu change de mot à midi.</li>
        <li><strong>Loto</strong> : le soir du tirage (lundi, mercredi et samedi), vers 20&nbsp;h&nbsp;45.</li>
        <li><strong>EuroMillions</strong> : le soir du tirage (mardi et vendredi), vers 21&nbsp;h&nbsp;30.</li>
        <li><strong>Keno</strong> : le tirage du soir est ajouté au plus tard dans la nuit.</li>
      </ul>
      <p class="mt-3">
        Chaque matin à 6&nbsp;h&nbsp;30, un contrôle automatique vérifie que les solutions Cémantix et Sutom
        du jour sont en ligne, et donne l'alerte sinon.
      </p>
    </div>
    <div class="card">
      <h2>Vérifications et corrections</h2>
      <ul class="list">
        <li>Une solution de jeu de mots n'est publiée qu'une fois validée par le jeu lui-même :
            100&nbsp;% pour Cémantix, partie gagnée pour Tusmo, titre complet pour Pédantix.</li>
        <li>Pour les loteries, seuls les résultats publiés par la FDJ font foi : vérifiez toujours votre ticket
            auprès d'un détaillant ou sur fdj.fr.</li>
        <li>Quand une erreur est repérée, la page est corrigée et republiée.</li>
      </ul>
    </div>
    <div class="card">
      <h2>Ce site n'est affilié à aucun des jeux présentés</h2>
      <p>
        Cémantix, Sutom, Tusmo, Pédantix, Wordle (The New York Times), le Loto, l'EuroMillions et le Keno sont des marques et jeux qui
        appartiennent à leurs éditeurs respectifs. Solutions du Jour se contente de documenter
        publiquement leurs résultats quotidiens à des fins d'information.
      </p>
      <p class="mt-3">
        Les jeux d'argent sont réservés aux plus de 18 ans : probabilités réelles et numéros d'aide sur la page
        <a href="/jeu-responsable/">Jeu responsable</a>. Éditeur, hébergeur et données personnelles :
        <a href="/mentions-legales/">mentions légales</a>.
      </p>
    </div>"""


def generate_about_page() -> None:
    """Génère docs/a-propos/index.html : qui publie, méthode et sources par jeu, horaires, corrections."""
    canonical = f"{SITE_URL}/a-propos/"
    html = render_page(
        title="À propos de Solutions du Jour",
        description="Présentation du site Solutions du Jour : solutions Cémantix, Sutom, Tusmo, Pédantix et résultats Loto/EuroMillions/Keno générés automatiquement chaque jour.",
        canonical=canonical,
        h1="À propos de Solutions du Jour",
        body_html=_about_body(),
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("À propos", canonical)],
        jsonld=[ORGANIZATION_JSONLD],
    )
    out_dir = DOCS_DIR / "a-propos"
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write(out_dir / "index.html", html)


def lottery_odds() -> dict:
    """Probabilités exactes (dénombrement des grilles) et retour moyen, à partir des règles du site."""
    from games.euromillions import EM_RANKS, EM_AVG_GAINS, EM_STAKE
    from games import keno

    loto_total = comb(49, 5) * 10
    loto_winning = sum(comb(5, b) * comb(44, 5 - b) * (1 if chance else 9)
                       for b in range(6) for chance in (0, 1) if b >= 2 or chance)
    em_total = comb(50, 5) * comb(12, 2)
    em_grids = [comb(5, b) * comb(45, 5 - b) * comb(2, s) * comb(10, 2 - s) for b, s in EM_RANKS]
    keno_returns = [keno.expected_return(n) for n in keno.PAYTABLE]
    return {
        "loto_jackpot": loto_total,
        "loto_any": round(loto_total / loto_winning),
        "loto_stake": 2.2,
        "em_jackpot": em_total,
        "em_any": round(em_total / sum(em_grids)),
        "em_stake": EM_STAKE,
        "em_return": sum(EM_AVG_GAINS[r] * em_grids[r - 1] / em_total for r in EM_AVG_GAINS),
        "keno_jackpot": round(1 / keno.hit_probability(10, 10)),
        "keno_any_10": 1 / keno.win_probability(10),
        "keno_return_min": min(keno_returns),
        "keno_return_max": max(keno_returns),
    }


def _responsible_faq(o: dict) -> list[tuple[str, str]]:
    return [
        ("Quelle est la probabilité de gagner le jackpot du Loto ?",
         f"Une grille de Loto a 1 chance sur {_fr_int(o['loto_jackpot'])} de trouver les 5 bons numéros et le numéro chance. "
         f"Toutes combinaisons confondues, elle gagne quelque chose environ 1 fois sur {o['loto_any']}, "
         "le plus petit gain se contentant de rembourser la mise."),
        ("Quelle est la probabilité de gagner le jackpot de l'EuroMillions ?",
         f"Une grille d'EuroMillions a 1 chance sur {_fr_int(o['em_jackpot'])} de trouver les 5 numéros et les 2 étoiles. "
         f"Elle remporte un rang de gain, quel qu'il soit, environ 1 fois sur {o['em_any']}."),
        ("Existe-t-il une méthode pour gagner plus souvent ?",
         "Non. Chaque tirage est indépendant : les numéros « en retard », les statistiques et les simulateurs "
         "décrivent le passé, ils ne prédisent pas le tirage suivant."),
        ("Qui appeler en cas de problème avec le jeu ?",
         "Joueurs Info Service répond au 09 74 75 13 13 (appel non surtaxé) et sur joueurs-info-service.fr. "
         "Le service est gratuit et anonyme."),
    ]


def _responsible_body(o: dict) -> str:
    years_loto = _fr_years(o["loto_jackpot"] / (3 * 52))
    years_em = _fr_years(o["em_jackpot"] / (2 * 52))
    return f"""    <div class="card">
      <h2>Les jeux d'argent sont interdits aux mineurs</h2>
      <p>
        La vente des jeux de la FDJ, dont le Loto, l'EuroMillions et le Keno, est interdite aux moins de 18 ans,
        en point de vente comme en ligne. Ce site publie des résultats : il ne vend aucun ticket et ne prend aucun pari.
      </p>
    </div>
    <div class="card">
      <h2>Vos vraies chances de gagner</h2>
      <div class="scroll-x">
        <table class="data-table">
          <thead><tr><th>Jeu</th><th class="ta-r">Gros lot</th><th class="ta-r">Un gain, quel qu'il soit</th></tr></thead>
          <tbody>
            <tr><td><strong>Loto</strong> (grille à {_fr_dec(o['loto_stake'])}&nbsp;€)</td><td class="ta-r">1 sur {_fr_int(o['loto_jackpot'])}</td><td class="ta-r">1 sur {o['loto_any']}</td></tr>
            <tr><td><strong>EuroMillions</strong> (grille à {_fr_dec(o['em_stake'])}&nbsp;€)</td><td class="ta-r">1 sur {_fr_int(o['em_jackpot'])}</td><td class="ta-r">1 sur {o['em_any']}</td></tr>
            <tr><td><strong>Keno</strong> (10 numéros cochés)</td><td class="ta-r">1 sur {_fr_int(o['keno_jackpot'])}</td><td class="ta-r">1 sur {_fr_dec(o['keno_any_10'])}</td></tr>
          </tbody>
        </table>
      </div>
      <p class="mt-3">
        Pour se représenter ces chiffres : en jouant une grille de Loto à chaque tirage, soit 3 par semaine,
        il faudrait en moyenne environ {years_loto} pour décrocher le jackpot une seule fois.
        À l'EuroMillions, à raison de 2 grilles par semaine, environ {years_em}.
      </p>
      <p class="fs-sm muted mt-2">Probabilités calculées en dénombrant toutes les grilles possibles, selon les règles officielles de chaque jeu.</p>
    </div>
    <div class="card">
      <h2>En moyenne, on perd de l'argent</h2>
      <p>
        Les gains redistribués sont toujours inférieurs aux mises : c'est ce qui finance les jeux.
        Au Keno, le barème officiel rend en moyenne entre {round(o['keno_return_min'] * 100)} et
        {round(o['keno_return_max'] * 100)} centimes pour 1&nbsp;€ misé, selon le nombre de numéros cochés
        (sans multiplicateur). À l'EuroMillions, hors jackpot, une grille à {_fr_dec(o['em_stake'])}&nbsp;€ rapporte
        en moyenne {_fr_dec(o['em_return'])}&nbsp;€ d'après les gains observés.
      </p>
      <p class="mt-3">
        Aucune méthode ne change ces probabilités. Nos simulateurs
        (<a href="/loto/simulateur/">Loto</a>, <a href="/euromillions/simulateur/">EuroMillions</a>,
        <a href="/keno/calcul-gains/">Keno</a>) montrent ce qu'une grille aurait rapporté sur des années de tirages :
        le bilan est presque toujours négatif.
      </p>
    </div>
    <div class="card">
      <h2>Garder le jeu sous contrôle</h2>
      <ul class="list">
        <li>Fixez un budget à l'avance, avec de l'argent que vous pouvez perdre, et arrêtez-vous quand il est atteint.</li>
        <li>Ne cherchez pas à vous refaire après une perte.</li>
        <li>Ne jouez jamais pour rembourser une dette ou payer une facture.</li>
        <li>En ligne, réglez des limites de dépôt et de mise dans votre compte de joueur.</li>
        <li>Faites des pauses, et parlez-en à un proche si le jeu prend trop de place.</li>
      </ul>
    </div>
    <div class="card">
      <h2>Les signes qui doivent alerter</h2>
      <ul class="list">
        <li>Vous jouez plus souvent, ou plus d'argent, que prévu.</li>
        <li>Vous empruntez de l'argent ou retardez des dépenses pour jouer.</li>
        <li>Vous cachez à vos proches le temps ou l'argent consacré au jeu.</li>
        <li>Vous pensez au jeu en permanence, ou vous êtes irritable quand vous ne jouez pas.</li>
      </ul>
    </div>
    <div class="card">
      <h2>Où trouver de l'aide</h2>
      <ul class="list">
        <li><strong>Joueurs Info Service</strong> : 09&nbsp;74&nbsp;75&nbsp;13&nbsp;13 (appel non surtaxé) et
            <a href="https://www.joueurs-info-service.fr/" rel="noopener" target="_blank">joueurs-info-service.fr</a>.
            Le service est gratuit et anonyme.</li>
        <li><strong>Autorité nationale des jeux (ANJ)</strong>, le régulateur des jeux d'argent en France :
            <a href="https://anj.fr/" rel="noopener" target="_blank">anj.fr</a>. Vous pouvez y demander une interdiction
            volontaire de jeux.</li>
      </ul>
    </div>"""


def generate_responsible_page() -> None:
    """Génère docs/jeu-responsable/index.html : 18+, probabilités réelles, conseils, aide."""
    canonical = f"{SITE_URL}/jeu-responsable/"
    odds = lottery_odds()
    faq = _responsible_faq(odds)
    html = render_page(
        title="Jeu responsable : vraies chances au Loto, EuroMillions et Keno",
        description=(f"Probabilités réelles de gagner au Loto (1 sur {_fr_int(odds['loto_jackpot'])}), à l'EuroMillions "
                     f"(1 sur {_fr_int(odds['em_jackpot'])}) et au Keno, conseils pour garder le contrôle et "
                     "numéro d'aide : 09 74 75 13 13."),
        canonical=canonical,
        h1="Jeu responsable",
        subtitle="Ce que valent vraiment vos chances, et où trouver de l'aide.",
        body_html=_responsible_body(odds) + faq_html(faq, open_first=False),
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Jeu responsable", canonical)],
        extra_head=faq_jsonld(faq),
    )
    out_dir = DOCS_DIR / "jeu-responsable"
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write(out_dir / "index.html", html)


_LEGAL_BODY = """    <div class="card">
      <h2>Éditeur</h2>
      <p>
        Le site solution-du-jour.fr est édité à titre non professionnel par un particulier.
        Conformément à la loi n°&nbsp;2004-575 du 21 juin 2004 pour la confiance dans l'économie numérique,
        l'éditeur a choisi de ne pas rendre public son nom ; ses éléments d'identification ont été
        communiqués à l'hébergeur. Le directeur de la publication est l'éditeur.
      </p>
    </div>
    <div class="card">
      <h2>Hébergeur</h2>
      <p>
        GitHub, Inc. (service GitHub Pages)<br>
        88 Colin P. Kelly Jr. Street, San Francisco, CA 94107, États-Unis<br>
        <a href="https://github.com/" rel="noopener" target="_blank">github.com</a>
      </p>
    </div>
    <div class="card">
      <h2>Données personnelles et cookies</h2>
      <p>
        Ce que le site collecte, les cookies éventuels et vos choix sont détaillés sur la page
        <a href="/confidentialite/">Données personnelles et cookies</a>.
      </p>
    </div>
    <div class="card">
      <h2>Marques et contenus cités</h2>
      <p>
        Cémantix, Sutom, Tusmo, Pédantix, Wordle, le Loto, l'EuroMillions et le Keno sont des marques ou des jeux
        appartenant à leurs éditeurs respectifs. Leur nom sert uniquement à identifier les jeux dont les résultats
        sont présentés. Les définitions issues du Wiktionnaire et les résumés de Wikipédia sont publiés sous
        licence Creative Commons BY-SA.
      </p>
    </div>
    <div class="card">
      <h2>Responsabilité</h2>
      <p>
        Les solutions et résultats sont publiés automatiquement et peuvent contenir des erreurs.
        Pour les loteries, seuls les résultats officiels de la FDJ font foi.
        La méthode de publication est décrite sur la page <a href="/a-propos/#methode">À propos</a>.
      </p>
    </div>"""


def generate_legal_page() -> None:
    """Génère docs/mentions-legales/index.html (éditeur anonyme, hébergeur, données, marques)."""
    canonical = f"{SITE_URL}/mentions-legales/"
    html = render_page(
        title="Mentions légales — Solutions du Jour",
        description="Mentions légales de solution-du-jour.fr : éditeur, hébergeur, données personnelles, cookies et mesure d'audience.",
        canonical=canonical,
        h1="Mentions légales",
        body_html=_LEGAL_BODY,
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Mentions légales", canonical)],
    )
    out_dir = DOCS_DIR / "mentions-legales"
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write(out_dir / "index.html", html)


_GOATCOUNTER_CARD = """    <div class="card">
      <h2>Mesure d'audience sans cookie</h2>
      <p>
        La fréquentation est mesurée avec <a href="https://www.goatcounter.com/" rel="noopener" target="_blank">GoatCounter</a>,
        un outil de statistiques qui n'utilise pas de cookie et ne conserve ni adresse IP ni identifiant permettant
        de vous suivre. Comme tout hébergeur, GitHub enregistre l'adresse IP des visiteurs à des fins de sécurité.
      </p>
    </div>"""

_NO_DATA_CARD = """    <div class="card">
      <h2>Aucun compte, aucun formulaire</h2>
      <p>
        Le site ne demande aucune donnée personnelle : il n'y a ni compte, ni formulaire, ni lettre d'information.
        Les simulateurs et calculateurs fonctionnent entièrement dans votre navigateur, sans rien enregistrer.
      </p>
    </div>"""


def _privacy_body() -> str:
    """Contenu de /confidentialite/, selon que la publicité (et Google Analytics) est active ou non."""
    if not core.ads_active():
        intro = """    <div class="card">
      <h2>En bref</h2>
      <p>Le site ne dépose aucun cookie et ne vous suit pas d'une page à l'autre.</p>
    </div>"""
        return "\n".join([intro, _NO_DATA_CARD, _GOATCOUNTER_CARD])

    ga_line = (
        "<li>Si vous l'acceptez, la fréquentation est aussi mesurée avec Google Analytics.</li>"
        if core.GA4_ID else ""
    )
    intro = f"""    <div class="card">
      <h2>En bref</h2>
      <ul class="list">
        <li>Le site est financé par de la publicité diffusée par Google AdSense.</li>
        <li>À votre première visite, un message de Google vous demande si vous acceptez les cookies publicitaires.
            Refuser est aussi simple qu'accepter, et ne vous empêche pas d'utiliser le site.</li>
        {ga_line}
        <li>Vous pouvez changer d'avis à tout moment avec le lien « Gérer les cookies », en bas des pages.</li>
      </ul>
    </div>"""
    ads_card = """    <div class="card">
      <h2>Publicité (Google AdSense)</h2>
      <p>
        Des annonces sont affichées par Google AdSense. Google et ses partenaires publicitaires peuvent déposer
        ou lire des cookies et des identifiants sur votre appareil pour afficher les annonces, limiter leur répétition,
        lutter contre la fraude et mesurer leur efficacité. Si vous l'acceptez, ces données servent aussi à vous
        montrer des annonces adaptées à vos centres d'intérêt.
      </p>
      <p class="mt-3">
        Vos choix sont recueillis par le message de consentement de Google, conforme au cadre TCF de l'IAB Europe.
        Si vous refusez, des annonces non personnalisées peuvent rester affichées.
      </p>
      <ul class="list mt-3">
        <li><a href="javascript:googlefc.callbackQueue.push(function(){googlefc.showRevocationMessage();});">Gérer les cookies</a>
            sur ce site (modifier ou retirer votre consentement).</li>
        <li><a href="https://policies.google.com/technologies/partner-sites?hl=fr" rel="noopener" target="_blank">Comment
            Google utilise les données des sites partenaires</a>.</li>
        <li><a href="https://myadcenter.google.com/" rel="noopener" target="_blank">Mon Ad Center</a> :
            vos paramètres publicitaires chez Google.</li>
      </ul>
      <p class="fs-sm muted mt-3">Les pages Wordle n'affichent pas de publicité.</p>
    </div>"""
    ga_card = """    <div class="card">
      <h2>Statistiques Google Analytics</h2>
      <p>
        Si vous acceptez la mesure d'audience dans le message de consentement, Google Analytics est chargé
        pour compter les visites (pages vues, durée, type d'appareil). Sinon, il n'est pas chargé du tout.
        Les données sont conservées 2 mois, la durée par défaut de Google Analytics.
      </p>
    </div>""" if core.GA4_ID else ""
    return "\n".join(c for c in [intro, ads_card, ga_card, _GOATCOUNTER_CARD, _NO_DATA_CARD] if c)


def generate_privacy_page() -> None:
    """Génère docs/confidentialite/index.html : données collectées, cookies, consentement."""
    canonical = f"{SITE_URL}/confidentialite/"
    html = render_page(
        title="Données personnelles et cookies — Solutions du Jour",
        description="Ce que solution-du-jour.fr collecte, les cookies déposés et comment gérer votre consentement.",
        canonical=canonical,
        h1="Données personnelles et cookies",
        body_html=_privacy_body(),
        breadcrumb=[("Accueil", f"{SITE_URL}/"), ("Données personnelles et cookies", canonical)],
    )
    out_dir = DOCS_DIR / "confidentialite"
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write(out_dir / "index.html", html)


def generate_ads_txt() -> None:
    """Écrit docs/ads.txt (vendeurs autorisés) quand la publicité est configurée."""
    if not core.ads_active():
        return
    pub = core.ADSENSE_CLIENT.removeprefix("ca-")
    atomic_write(DOCS_DIR / "ads.txt", core.ADS_TXT_LINE.format(pub=pub) + "\n")


def generate_site_pages() -> None:
    """Pages du site hors jeux : à propos, jeu responsable, mentions légales, données personnelles,
    404, et ads.txt si la publicité est configurée."""
    generate_about_page()
    generate_responsible_page()
    generate_legal_page()
    generate_privacy_page()
    generate_404_page()
    generate_ads_txt()


def generate_404_page() -> None:
    """Génère docs/404.html (servie par GitHub Pages pour toute URL inconnue) : noindex, non comptée."""
    head = """  <title>Page introuvable — Solutions du Jour</title>
  <meta name="robots" content="noindex">"""
    body = f"""<div class="card ta-c">
    <h2>Cette page n'existe pas</h2>
    <p class="muted mb-4">La page que vous cherchez a peut-être été déplacée ou supprimée.</p>
    <a class="btn" href="/">Retour à l'accueil</a>
  </div>
{other_games_html()}"""
    html = page_shell(head=head, h1="Page introuvable", header_extra='<p class="subtitle">Erreur 404</p>',
                      body=body, footer_note='<p><a href="/">Accueil</a> · Site non officiel</p>', analytics=False)
    atomic_write(DOCS_DIR / "404.html", html)
