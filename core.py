"""
core.py — Utilitaires partagés pour tous les jeux.
"""

import json
import re
import time
import unicodedata
import urllib.request
from datetime import date, datetime
from html import escape as _html_escape
from pathlib import Path
from zoneinfo import ZoneInfo

import cloudscraper

# ── Configuration globale ─────────────────────────────────────────────────────

SITE_URL = "https://solution-du-jour.fr"
DOCS_DIR = Path("docs")

PARIS_TZ = ZoneInfo("Europe/Paris")

# Clé IndexNow — non secrète, doit juste correspondre à docs/<INDEXNOW_KEY>.txt
INDEXNOW_KEY = "a13f0c2b6e4d4f9a8c1b7e2d5a90c3f1"

MONTHS_FR = [
    "", "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]

DAYS_FR = [
    "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche",
]

# Session cloudscraper partagée (gère les défis Cloudflare JS)
_session = cloudscraper.create_scraper()


# ── Helpers ───────────────────────────────────────────────────────────────────

def date_fr(d: date) -> str:
    """Retourne une date en français : 'samedi 28 février 2026'."""
    return f"{DAYS_FR[d.weekday()]} {d.day} {MONTHS_FR[d.month]} {d.year}"


def date_fr_short(d: date) -> str:
    """Retourne une date en français sans le jour de semaine : '1er septembre 2026', '3 septembre 2026'."""
    day = "1er" if d.day == 1 else str(d.day)
    return f"{day} {MONTHS_FR[d.month]} {d.year}"


def month_fr(ym: str) -> str:
    """'2026-06' → 'juin 2026'."""
    y, m = int(ym[:4]), int(ym[5:7])
    return f"{MONTHS_FR[m]} {y}"


def de_month_fr(ym: str) -> str:
    """'2026-08' -> "d'août 2026" ; '2026-06' -> 'de juin 2026'."""
    label = month_fr(ym)
    return f"d’{label}" if label[0] in "ao" else f"de {label}"


def group_by_month(entries: list[dict]) -> dict[str, list[dict]]:
    """Regroupe des entrées d'archive (triées DESC par 'date') par clé 'YYYY-MM'."""
    months: dict[str, list[dict]] = {}
    for e in entries:
        ym = e["date"][:7]
        months.setdefault(ym, []).append(e)
    return months


def group_by_year(entries: list[dict]) -> dict[str, list[dict]]:
    """Regroupe des entrées d'archive (triées DESC par 'date') par clé 'YYYY'."""
    years: dict[str, list[dict]] = {}
    for e in entries:
        y = e["date"][:4]
        years.setdefault(y, []).append(e)
    return years


def updated_block(dt_iso: str) -> str:
    """Bloc 'Mis à jour le ... à HHhMM' sous un H1 de page index (jamais sur une archive)."""
    dt = datetime.fromisoformat(dt_iso)
    label = f"{date_fr(dt.date())} à {dt.hour:02d}h{dt.minute:02d}"
    return f'  <p class="updated-block"><time datetime="{dt_iso}">Mis à jour le {label}</time></p>'


def iso_paris(d: date, hh: int, mm: int) -> str:
    """ISO 8601 avec offset Paris correct (+01:00 CET / +02:00 CEST selon la saison)."""
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=PARIS_TZ).isoformat()


def utc_iso_to_paris(s: str) -> str:
    """Convertit un ISO 8601 (UTC, avec 'Z' ou offset) vers l'heure de Paris."""
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo("UTC"))
    return dt.astimezone(PARIS_TZ).replace(microsecond=0).isoformat()


def published_iso(d: date, generated_at: str | None, hh: int, mm: int) -> str:
    """Heure réelle de publication (generated_at, écrit une seule fois à la 1re génération),
    à défaut d à hh:mm (vieilles archives importées sans generated_at)."""
    return utc_iso_to_paris(generated_at) if generated_at else iso_paris(d, hh, mm)


# Tirages Loto / EuroMillions antérieurs à cette année : la page reste en ligne et liée depuis les
# listes annuelles, mais sort de l'index (noindex) et du sitemap. Ces 4 605 pages de même gabarit
# formaient les trois quarts du site ; l'index est gardé pour les pages utiles.
# Ne pas bloquer ces URLs dans robots.txt : Google doit pouvoir les relire pour voir le noindex.
DRAW_INDEX_FROM_YEAR = 2026


def draw_indexable(d: date) -> bool:
    """Vrai si la page de ce tirage Loto / EuroMillions doit être indexée et figurer au sitemap."""
    return d.year >= DRAW_INDEX_FROM_YEAR


def draw_robots(d: date) -> str:
    """Contenu de la balise meta robots de la page d'un tirage Loto / EuroMillions."""
    if draw_indexable(d):
        return "index, follow, max-image-preview:large, max-snippet:-1"
    return "noindex, follow"


FEED_LINK_TAG = f'  <link rel="alternate" type="application/atom+xml" title="Solutions du Jour" href="{SITE_URL}/feed.xml">'

OG_IMAGE_DEFAULT = f"{SITE_URL}/og-image.png"


def og_image_url(game: str, d: date) -> str:
    """Image sociale datée (générée par og_images.py) si elle existe, sinon l'image
    générique — même dimensions (1200×630), donc les balises og:image:* restent valides."""
    if (DOCS_DIR / game / "img" / f"{d.isoformat()}.png").exists():
        return f"{SITE_URL}/{game}/img/{d.isoformat()}.png"
    return OG_IMAGE_DEFAULT


def ping_indexnow(urls: list[str]) -> bool:
    """Notifie IndexNow (Bing, Yandex, Seznam...) qu'une liste d'URLs a changé.
    Best-effort : ne lève jamais d'exception, retourne False en cas d'échec."""
    if not urls:
        return False
    payload = json.dumps({
        "host": SITE_URL.split("//", 1)[1],
        "key": INDEXNOW_KEY,
        "keyLocation": f"{SITE_URL}/{INDEXNOW_KEY}.txt",
        "urlList": urls,
    }).encode("utf-8")
    try:
        req = urllib.request.Request(
            "https://api.indexnow.org/indexnow",
            data=payload,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"   IndexNow : {resp.status}")
            return 200 <= resp.status < 300
    except Exception as e:
        print(f"   ⚠ ping_indexnow : {e}")
        return False


def faq_jsonld(items: list[tuple[str, str]]) -> str:
    """Bloc <script type="application/ld+json"> FAQPage à partir de paires (question, réponse)."""
    payload = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            }
            for q, a in items
        ],
    }
    return (
        '  <script type="application/ld+json">\n'
        f'  {json.dumps(payload, ensure_ascii=False)}\n'
        '  </script>'
    )


def faq_html(items: list[tuple[str, str]], *, open_first: bool = False) -> str:
    """FAQ visible en <details> — open_first=True ouvre la 1re question par défaut (archives)."""
    if not items:
        return ""
    rows = []
    for i, (q, a) in enumerate(items):
        open_attr = " open" if (open_first and i == 0) else ""
        rows.append(
            f'      <details{open_attr}>\n'
            f'        <summary>{_html_escape(q)}</summary>\n'
            f'        <p>{_html_escape(a)}</p>\n'
            f'      </details>'
        )
    rows_html = "\n".join(rows)
    return (
        '\n    <div class="card faq-card">'
        '\n      <h2>Questions fréquentes</h2>'
        f'\n{rows_html}'
        '\n    </div>'
    )


def hint_levels_html(levels: list[tuple[str, str, str]], mode: str) -> str:
    """Rend les niveaux d'indices progressifs.
    levels : liste de (titre, description, mots_html), un triplet par niveau.
    mode "details" : <details> natifs indépendants (page du jour, cliquables sans spoiler global).
    mode "plain"   : texte visible directement, sans interaction (archives passées).
    """
    parts = []
    for title, desc, words in levels:
        words_html = words or "<em>Aucun indice disponible</em>"
        if mode == "details":
            parts.append(
                '\n      <div class="hint-level hint-level-native">'
                '\n        <details>'
                f'\n          <summary class="hint-btn">{title}</summary>'
                '\n          <div class="hint-content-native">'
                f'\n            <p>{desc}</p>'
                f'\n            <div class="hint-words">{words_html}</div>'
                '\n          </div>'
                '\n        </details>'
                '\n      </div>'
            )
        else:
            parts.append(
                '\n      <div class="hint-level">'
                f'\n        <h3 class="fs-md mb-1">{title}</h3>'
                '\n        <div class="hint-plain">'
                f'\n          <p>{desc}</p>'
                f'\n          <div class="hint-words">{words_html}</div>'
                '\n        </div>'
                '\n      </div>'
            )
    return "".join(parts)


def solution_box_html(word: str, reveal: bool) -> str:
    """Bloc solution : en clair (archives) ou flouté avec bouton JS de révélation (page du jour)."""
    if reveal:
        return (
            '\n      <div class="solution-box">'
            f'\n        <span class="solution-word">{word}</span>'
            '\n      </div>'
        )
    return (
        '\n      <div class="solution-box">'
        '\n        <div class="solution-blur" id="solution-wrap">'
        f'\n          <span class="solution-word">{word}</span>'
        '\n        </div>'
        '\n        <button class="reveal-btn" id="reveal-btn" onclick="revealSolution()">'
        '\n          Cliquer pour révéler la réponse'
        '\n        </button>'
        '\n      </div>'
    )


def breadcrumb_html(items: list[tuple[str, str]]) -> str:
    """Fil d'Ariane visible — items : liste de (nom, url), le dernier sans lien."""
    parts = []
    for i, (name, url) in enumerate(items):
        if i == len(items) - 1:
            parts.append(f'<span>{_html_escape(name)}</span>')
        else:
            parts.append(f'<a href="{url}">{_html_escape(name)}</a> &rsaquo;')
    return (
        '<nav class="breadcrumb" aria-label="Fil d\'Ariane">\n  '
        + '\n  '.join(parts)
        + '\n</nav>'
    )


def breadcrumb_jsonld(items: list[tuple[str, str]]) -> dict:
    """JSON-LD BreadcrumbList — items : liste de (nom, url)."""
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": url}
            for i, (name, url) in enumerate(items)
        ],
    }


# ── Thème « Portail clair » : gabarit commun à toutes les pages ──────────────
# Toute page passe par page_shell() : <head> commun (charset, favicon, CSS, GoatCounter)
# + barre de navigation + en-tête de page (fil d'Ariane, H1) + pied de page.
# Les balises SEO propres à chaque page (title, canonical, OG, JSON-LD…) restent écrites
# par chaque template et sont passées telles quelles dans `head`.

CSS_HREF = "/css/style.css?v=8"

GOATCOUNTER_TAG = (
    '  <script data-goatcounter="https://j0hanj0han.goatcounter.com/count"\n'
    '          async src="https://gc.zgo.at/count.js"></script>'
)

# ── Publicité (Google AdSense) et Google Analytics ───────────────────────────
# Vider ADSENSE_CLIENT éteint tout : ni balise Google, ni emplacement, ni ads.txt, et la page
# « Données personnelles » redit que le site ne dépose aucun cookie (régénérer le site ensuite).
# Les identifiants sont publics (ils figurent dans le HTML) : ils se règlent ici, dans le code.
ADSENSE_CLIENT = "ca-pub-4622998410555338"  # identifiant éditeur ("" = publicité éteinte)
# data-ad-slot des blocs d'annonces display créés dans AdSense (Annonces > Par bloc d'annonces).
# Un emplacement dont l'identifiant est vide n'est pas affiché.
ADSENSE_SLOTS = {
    "contenu": "2637811477",  # sdj-contenu : juste après le bloc de la solution ou du tirage
    "bas": "2438180122",      # sdj-bas : en fin de contenu
    "colonne": "5954239955",  # sdj-colonne : haut de la colonne latérale, écrans larges seulement
    # Jeux de mots, petits écrans seulement : sous les dates, avant l'introduction.
    # Même bloc que la colonne : les deux ne s'affichent jamais ensemble, et les rapports AdSense
    # par plate-forme les distinguent.
    "haut": "5954239955",
}
# Taille fixe de chaque emplacement (style en ligne sur <ins>, comme le permet AdSense) :
# la place est réservée avant l'arrivée de l'annonce, donc la page ne bouge pas (CLS).
AD_SLOT_STYLES = {
    "contenu": "display:block;width:100%;height:280px",
    "bas": "display:block;width:100%;height:280px",
    "colonne": "display:block;width:300px;height:600px",
    "haut": "display:block;width:100%;height:250px",
}
# Google Analytics 4 (sert à candidater à Journey by Mediavine). Chargé seulement après
# consentement, via le message RGPD de Google (mode consentement à activer dans AdSense).
GA4_ID = "G-2MXBE847NC"  # ID de mesure ("" = pas d'Analytics)
# Jeux sans publicité : les réponses Wordle sont lues sur l'API du NYT, dont les conditions
# d'utilisation l'interdisent ; on ne monétise pas ces pages.
NO_ADS_GAMES = frozenset({"wordle"})
# Ligne ads.txt de Google (f08c47fec0942fa0 = identifiant de Google auprès du TAG).
ADS_TXT_LINE = "google.com, {pub}, DIRECT, f08c47fec0942fa0"
# Blocs principaux après lesquels se place l'emplacement « contenu » : le mot de la solution
# (solution_box_html ; pas « solution-box », que Sutom et Tusmo emploient aussi pour l'indice
# « première lettre ») ou le ticket du tirage (loteries).
_CONTENT_AD_ANCHORS = ('class="solution-word"', 'class="card ticket"')
_DIV_TAG = re.compile(r"<(/?)div\b[^>]*>", re.I)


def ads_active() -> bool:
    """Vrai si la publicité est configurée (identifiant éditeur renseigné)."""
    return bool(ADSENSE_CLIENT)


def ads_allowed(game: str | None, analytics: bool = True) -> bool:
    """La page charge-t-elle AdSense (et le message de consentement) ?

    Non pour Wordle et pour les pages non comptées (404, pages « indisponible »).
    """
    return ads_active() and analytics and game not in NO_ADS_GAMES


def ads_head_html() -> str:
    """Balises <head> : file d'attente du message RGPD, script AdSense et, si GA4_ID, Analytics
    chargé seulement si le visiteur accepte la mesure d'audience (ou hors Europe)."""
    if not ads_active():
        return ""
    tags = [
        "  <script>window.googlefc=window.googlefc||{};"
        "googlefc.callbackQueue=googlefc.callbackQueue||[];</script>",
        '  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js'
        f'?client={ADSENSE_CLIENT}" crossorigin="anonymous"></script>',
    ]
    if GA4_ID:
        # Mode consentement « de base » : gtag.js n'est chargé qu'une fois le choix connu.
        # 1 = accordé, 3 = sans objet (visiteur hors des pays où le RGPD s'applique).
        tags.append(
            "  <script>googlefc.callbackQueue.push({CONSENT_MODE_DATA_READY:function(){"
            "var s=googlefc.getGoogleConsentModeValues().analyticsStoragePurposeConsentStatus;"
            "if(s!==1&&s!==3)return;"
            "window.dataLayer=window.dataLayer||[];window.gtag=function(){dataLayer.push(arguments);};"
            "gtag('consent','default',{analytics_storage:'granted',ad_storage:'denied',"
            "ad_user_data:'denied',ad_personalization:'denied'});"
            f"gtag('js',new Date());gtag('config','{GA4_ID}');"
            "var t=document.createElement('script');t.async=true;"
            f"t.src='https://www.googletagmanager.com/gtag/js?id={GA4_ID}';"
            "document.head.appendChild(t);}});</script>"
        )
    return "\n".join(tags)


def ad_slot_html(name: str) -> str:
    """Emplacement d'annonce (libellé « Publicité » + bloc AdSense de taille fixe), ou "" s'il
    n'est pas configuré."""
    slot = ADSENSE_SLOTS.get(name, "")
    if not (ads_active() and slot):
        return ""
    return (f'<div class="ad-slot ad-slot--{name}">\n'
            '  <p class="ad-label">Publicité</p>\n'
            f'  <ins class="adsbygoogle" style="{AD_SLOT_STYLES[name]}" '
            f'data-ad-client="{ADSENSE_CLIENT}" data-ad-slot="{slot}"></ins>\n'
            '</div>')


# Remplit chaque emplacement visible ; retire ceux masqués par le CSS (colonne sur mobile, haut
# sur ordinateur), sinon AdSense signalerait un bloc de largeur nulle.
# Bloc resté sans annonce (ou script AdSense bloqué) : replié s'il est encore sous l'écran. Visible,
# il garde sa hauteur (min-height du CSS), sinon la page sauterait sous le doigt du lecteur ; celui
# du haut montre alors la carte « Autres jeux du jour » au lieu d'un vide. La colonne est repliée
# par le CSS dans tous les cas (.is-empty).
ADS_LOADER_SCRIPT = (
    "<script>(function(){var q=window.adsbygoogle=window.adsbygoogle||[];"
    "document.querySelectorAll('.ad-slot').forEach(function(s){"
    "if(!s.offsetWidth){s.remove();return;}"
    "var i=s.querySelector('ins');"
    "function vide(v){"
    "if(v&&s.getBoundingClientRect().top>=innerHeight){s.style.display='none';return;}"
    "s.classList.toggle('is-empty',v);"
    "var o=document.querySelector('.sidebar .other-games');"
    "if(v&&o&&s.matches('.ad-slot--haut')&&!s.querySelector('.other-games'))s.appendChild(o.cloneNode(true));}"
    "new MutationObserver(function(){if(i.dataset.adStatus)vide(i.dataset.adStatus==='unfilled');})"
    ".observe(i,{attributes:true,attributeFilter:['data-ad-status']});"
    "setTimeout(function(){if(!window.adsbygoogle.loaded)vide(true);},4000);"
    "q.push({});});})();</script>"
)

# Lien de retrait du consentement (obligatoire avec le message RGPD de Google).
CONSENT_LINK_HTML = (
    '<a href="javascript:googlefc.callbackQueue.push(function(){googlefc.showRevocationMessage();});">'
    "Gérer les cookies</a>"
)


def insert_content_ad(body: str, ad_html: str) -> str:
    """Place `ad_html` juste après le bloc de premier niveau qui contient la solution (jeux de mots)
    ou le ticket du tirage (loteries). Sans ce repère, la page n'a pas d'emplacement « contenu »."""
    if not ad_html:
        return body
    positions = [body.find(a) for a in _CONTENT_AD_ANCHORS if a in body]
    if not positions:
        return body
    end = _top_level_block_end(body, min(positions))
    return body if end is None else f"{body[:end]}\n{ad_html}{body[end:]}"


# Repère sous l'emplacement « haut » : la flèche part de l'annonce vers les indices. Ne jamais la
# placer au-dessus : le règlement AdSense interdit les flèches qui désignent une annonce. Simple
# texte, pas un lien, pour ne pas provoquer de clics accidentels à côté de l'annonce.
SCROLL_CUE_HTML = (
    '<p class="scroll-cue">Indices et solution juste en dessous '
    '<span aria-hidden="true">↓</span></p>'
)


def insert_top_ad(body: str, ad_html: str) -> str:
    """Jeux de mots : place `ad_html` et le repère de défilement avant la première carte
    (introduction). Rien si cette carte donne déjà la solution ou si la page n'en donne pas."""
    first_card = body.find('<div class="card')
    solution = body.find('class="solution-word"')
    if not ad_html or first_card < 0 or solution < 0:
        return body
    end = _top_level_block_end(body, first_card)
    if end is None or end > solution:
        return body
    return f"{body[:first_card]}{ad_html}\n{SCROLL_CUE_HTML}\n    {body[first_card:]}"


def _top_level_block_end(body: str, pos: int) -> int | None:
    """Fin du <div> de premier niveau qui contient la position `pos` (None s'il n'est pas fermé)."""
    depth = 0
    for m in _DIV_TAG.finditer(body):
        depth += -1 if m.group(1) else 1
        if m.start() > pos and depth == 0:
            return m.end()
    return None


# Logo = le favicon 🎯 redessiné (cible + fléchette), identique sur tous les systèmes.
LOGO_SVG = (
    '<svg class="brand-mark" viewBox="0 0 32 32" aria-hidden="true">'
    '<circle cx="15" cy="17" r="14" fill="#e5383b"/>'
    '<circle cx="15" cy="17" r="10.5" fill="#fff"/>'
    '<circle cx="15" cy="17" r="7" fill="#e5383b"/>'
    '<circle cx="15" cy="17" r="3.6" fill="#fff"/>'
    '<circle cx="15" cy="17" r="1.6" fill="#e5383b"/>'
    '<path d="M15.6 16.4L27 5" stroke="#cbd5e1" stroke-width="2" stroke-linecap="round"/>'
    '<path d="M25.2 3.2l2.2 2.4 3.4-1-2.4-2.2z" fill="#2f5bea"/>'
    '<path d="M27.4 5.6l1.4 3.2 1-3.4-2.4-2.2z" fill="#1d3fbf"/>'
    '</svg>'
)

# (jeu, nom, chemin, description courte)
NAV_WORD_GAMES = [
    ("cemantix", "Cémantix", "/cemantix/", "Mot secret, proximité sémantique"),
    ("sutom", "Sutom", "/sutom/", "Le Wordle français"),
    ("tusmo", "Tusmo", "/tusmo/", "Le mot du jour"),
    ("pedantix", "Pédantix", "/pedantix/", "Article Wikipédia secret"),
    ("wordle", "Wordle", "/wordle/", "Réponse NYT, en anglais"),
]
NAV_LOTTERIES = [
    ("loto", "Loto", "/loto/", "Lundi, mercredi et samedi"),
    ("euromillions", "EuroMillions", "/euromillions/", "Mardi et vendredi"),
    ("keno", "Keno", "/keno/", "Un tirage chaque soir"),
]
NAV_TOOLS = [
    ("loto", "Simulateur Loto", "/loto/simulateur/"),
    ("euromillions", "Simulateur EuroMillions", "/euromillions/simulateur/"),
    ("keno", "Calcul des gains Keno", "/keno/calcul-gains/"),
    ("loto", "Statistiques Loto", "/loto/stats/"),
    ("euromillions", "Statistiques EuroMillions", "/euromillions/stats/"),
    ("keno", "Statistiques Keno", "/keno/stats/"),
    ("cemantix", "Indices Cémantix", "/cemantix/indice/"),
]
FOOTER_SITE_LINKS = [
    ("À propos et méthode", "/a-propos/"),
    ("Jeu responsable", "/jeu-responsable/"),
    ("Mentions légales", "/mentions-legales/"),
    ("Données personnelles", "/confidentialite/"),
    ("Flux Atom", "/feed.xml"),
]
LOTTERY_KEYS = frozenset(key for key, *_ in NAV_LOTTERIES)
GAME_NAMES = {key: name for key, name, *_ in NAV_WORD_GAMES + NAV_LOTTERIES}
# Colonne latérale : liens propres à chaque jeu (toutes ces pages existent dans docs/).
GAME_LINKS: dict[str, list[tuple[str, str]]] = {
    "cemantix": [("Solution du jour", "/cemantix/"), ("Indices du jour", "/cemantix/indice/"),
                 ("Archives des solutions", "/cemantix/archive/"), ("Comment jouer", "/cemantix/comment-jouer/"),
                 ("Astuces", "/cemantix/astuces/"), ("Statistiques des mots", "/cemantix/statistiques/")],
    "sutom": [("Solution du jour", "/sutom/"), ("Archives des solutions", "/sutom/archive/"),
              ("Comment jouer", "/sutom/comment-jouer/"), ("Meilleurs mots de départ", "/sutom/meilleurs-mots/")],
    "tusmo": [("Solution du jour", "/tusmo/"), ("Archives des solutions", "/tusmo/archive/"),
              ("Comment jouer", "/tusmo/comment-jouer/"), ("Meilleurs mots de départ", "/tusmo/meilleurs-mots/")],
    "pedantix": [("Solution du jour", "/pedantix/"), ("Archives des solutions", "/pedantix/archive/")],
    "wordle": [("Réponse du jour", "/wordle/"), ("Archives des réponses", "/wordle/archive/")],
    "loto": [("Dernier tirage", "/loto/"), ("Vérifier ma grille", "/loto/#verifier"),
             ("Simulateur de gains", "/loto/simulateur/"), ("Statistiques des numéros", "/loto/stats/"),
             ("Archives des tirages", "/loto/archive/")],
    "euromillions": [("Dernier tirage", "/euromillions/"), ("Vérifier ma grille", "/euromillions/#verifier"),
                     ("Simulateur de gains", "/euromillions/simulateur/"),
                     ("Statistiques des numéros", "/euromillions/stats/"),
                     ("Archives des tirages", "/euromillions/archive/")],
    "keno": [("Dernier tirage", "/keno/"), ("Calcul des gains", "/keno/calcul-gains/"),
             ("Statistiques des numéros", "/keno/stats/")],
}
DRAW_SCHEDULE = {
    "loto": "Tirage le lundi, le mercredi et le samedi soir.",
    "euromillions": "Tirage le mardi et le vendredi soir.",
    "keno": "Un tirage chaque soir.",
}
_DAYS_ABBR = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
_MONTHS_ABBR = ("", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def ticket_open(game_name: str, d: date) -> str:
    """Ouvre la carte « ticket du jour » (résultat d'un tirage) : souche datée + corps.

    La souche est décorative (aria-hidden) : la date figure déjà dans le H2 du corps.
    Fermer avec TICKET_CLOSE.
    """
    return (f'<div class="card ticket">\n'
            f'      <div class="ticket-stub" aria-hidden="true">'
            f'<span class="ticket-game">{game_name}</span>'
            f'<span class="ticket-day">{DAYS_FR[d.weekday()]}</span>'
            f'<span class="ticket-date">{d.day}</span>'
            f'<span class="ticket-month">{MONTHS_FR[d.month]} {d.year}</span></div>\n'
            f'      <div class="ticket-body">')


TICKET_CLOSE = "      </div>\n    </div>"


def date_strip_html(game: str, latest: str, past_desc: list[str], current: str | None = None,
                    window: int = 7) -> str:
    """Bandeau des jours (ou tirages) autour de la page, du plus ancien au plus récent.

    latest    : date ISO de la page du jour (docs/<jeu>/index.html)
    past_desc : dates ISO des archives (docs/<jeu>/archive/<date>.html), de la plus récente à la plus ancienne
    current   : date de la page affichée ; None = page du jour. Les liens sont relatifs à cette page.
    """
    dates = [latest] + [d for d in past_desc if d != latest]
    pos = 0 if current is None else dates.index(current)
    start = max(0, min(pos - window // 2, len(dates) - window))
    name = GAME_NAMES.get(game, "")
    items = []
    for k in range(min(len(dates), start + window) - 1, start - 1, -1):
        d = date.fromisoformat(dates[k])
        label = (f'<span class="sr-only">{name} du {date_fr(d)}</span>'
                 f'<span class="ds-wd" aria-hidden="true">{_DAYS_ABBR[d.weekday()]}</span>'
                 f'<span class="ds-d" aria-hidden="true">{d.day}</span>'
                 f'<span class="ds-m" aria-hidden="true">{_MONTHS_ABBR[d.month]}</span>')
        if k == pos:
            items.append(f'<li><span class="ds-item is-current" aria-current="date">{label}</span></li>')
        else:
            if current is None:
                href = f"archive/{dates[k]}"
            else:
                href = "../" if k == 0 else dates[k]
            items.append(f'<li><a class="ds-item" href="{href}">{label}</a></li>')
    what = "tirages" if game in LOTTERY_KEYS else "jours"
    return (f'<nav class="date-strip" aria-label="Autres {what}">\n  <ol>\n    '
            + "\n    ".join(items) + "\n  </ol>\n</nav>")
# Bandeau 18+ des pages de loterie (message de prévention officiel + lien vers la page dédiée).
RESPONSIBLE_STRIP_HTML = (
    '<p class="rg-strip"><span class="rg-age">18+</span> '
    "Jouer comporte des risques : endettement, isolement, dépendance. Pour être aidé, appelez le "
    "09&nbsp;74&nbsp;75&nbsp;13&nbsp;13 (appel non surtaxé). "
    '<a href="/jeu-responsable/">Jouer de façon responsable</a></p>'
)


def _nav_group(label: str, items: list[tuple], game: str | None, tools: bool = False) -> str:
    lis = []
    current = False
    for item in items:
        key, name, path = item[0], item[1], item[2]
        small = f"<small>{item[3]}</small>" if len(item) > 3 else ""
        aria = ' aria-current="page"' if (not tools and key == game) else ""
        current = current or bool(aria)
        lis.append(f'<li data-game="{key}"><a href="{path}"{aria}>{name}{small}</a></li>')
    group_cls = "nav-group is-current" if current else "nav-group"
    sub_cls = "nav-sub is-tools" if tools else "nav-sub"
    return (
        f'      <li class="{group_cls}"><button class="nav-group-label" type="button">{label}</button>\n'
        f'        <ul class="{sub_cls}">{"".join(lis)}</ul></li>'
    )


def site_header_html(game: str | None = None) -> str:
    """Barre du haut : logo + menus Jeux de mots / Loteries / Outils (CSS seul, sans JS)."""
    return (
        '<a class="skip-link" href="#contenu">Aller au contenu</a>\n'
        '<header class="topbar">\n'
        '  <div class="topbar-inner">\n'
        f'    <a class="brand" href="/">{LOGO_SVG}<span>solution du jour<span class="brand-tld">.fr</span></span></a>\n'
        '    <nav class="mainnav" aria-label="Jeux et outils">\n'
        '      <ul>\n'
        f'{_nav_group("Jeux de mots", NAV_WORD_GAMES, game)}\n'
        f'{_nav_group("Loteries", NAV_LOTTERIES, game)}\n'
        f'{_nav_group("Outils", NAV_TOOLS, game, tools=True)}\n'
        '      </ul>\n'
        '    </nav>\n'
        '  </div>\n'
        '</header>'
    )


def site_footer_html(note_html: str = "", consent: bool = False) -> str:
    """Pied de page en 4 colonnes + mentions. note_html : liens/mentions propres à la page ;
    consent : ajoute « Gérer les cookies » (pages qui chargent le message de consentement)."""
    def col(title: str, links: list[tuple[str, str]], extra: str = "") -> str:
        lis = "".join(f'<li><a href="{url}">{name}</a></li>' for name, url in links)
        return f'      <div><h2>{title}</h2><ul>{lis}{extra}</ul></div>'

    note = f'\n    <div class="footer-note">\n{note_html.strip()}\n    </div>' if note_html.strip() else ""
    return (
        '<footer class="site-footer">\n'
        '  <div class="footer-inner">\n'
        '    <div class="footer-cols">\n'
        f'{col("Jeux de mots", [(n, p) for _, n, p, _ in NAV_WORD_GAMES])}\n'
        f'{col("Loteries", [(n, p) for _, n, p, _ in NAV_LOTTERIES])}\n'
        f'{col("Outils", [(n, p) for _, n, p in NAV_TOOLS])}\n'
        f'{col("Le site", FOOTER_SITE_LINKS, f"<li>{CONSENT_LINK_HTML}</li>" if consent else "")}\n'
        f'    </div>{note}\n'
        '    <div class="footer-legal">\n'
        '      <p>Site indépendant, non affilié à la FDJ, au New York Times ni aux auteurs des jeux. '
        'Solutions et résultats publiés automatiquement.</p>\n'
        "      <p>Les jeux d'argent sont interdits aux mineurs. Besoin d'aide : 09 74 75 13 13 "
        '(Joueurs Info Service, appel non surtaxé).</p>\n'
        '    </div>\n'
        '  </div>\n'
        '</footer>'
    )


def aside_html(game: str | None) -> str:
    """Colonne latérale d'une page de jeu : liens du jeu (+ calendrier des tirages) et autres jeux du jour."""
    if game not in GAME_LINKS:
        return ""
    lis = "".join(f'<li><a href="{url}">{label}</a></li>' for label, url in GAME_LINKS[game])
    schedule = f'\n      <p class="fs-sm muted mt-3">{DRAW_SCHEDULE[game]}</p>' if game in DRAW_SCHEDULE else ""
    return f"""<div class="card aside-links">
      <h2>{GAME_NAMES[game]}</h2>
      <ul class="link-list">{lis}</ul>{schedule}
    </div>
{other_games_html(game)}"""


def other_games_html(current: str | None = None, extra: list[tuple[str, str]] | None = None) -> str:
    """Carte « Autres jeux du jour » : liens vers tous les autres jeux (+ liens propres à la page).

    extra : [(libellé, href)] affichés en tête (ex. simulateur du jeu courant).
    """
    lis = [f'<li><a class="chip" href="{href}">{label}</a></li>' for label, href in (extra or [])]
    for key, name, path, _ in NAV_WORD_GAMES + NAV_LOTTERIES:
        if key != current:
            lis.append(f'<li data-game="{key}"><a class="chip" href="{path}">{name}</a></li>')
    items = "\n        ".join(lis)
    return f"""
    <div class="card other-games">
      <h2>Autres jeux du jour</h2>
      <ul class="chip-list">
        {items}
      </ul>
    </div>"""


_LEADING_BREADCRUMB = re.compile(r'^\s*(<nav class="breadcrumb".*?</nav>)\s*', re.S)


def page_shell(
    *,
    head: str,
    h1: str,
    body: str,
    game: str | None = None,
    header_extra: str = "",
    footer_note: str = "",
    scripts: str = "",
    main_class: str = "",
    analytics: bool = True,
    date_strip: str = "",
    aside: str | None = None,
    ads: bool | None = None,
) -> str:
    """Page complète au thème « Portail clair ».

    head         : balises propres à la page (title, description, robots, canonical, OG, JSON-LD…)
    h1           : contenu du H1 (HTML)
    body         : contenu principal ; un fil d'Ariane en tête est remonté au-dessus du H1
    game         : clé du jeu (couleur d'accent + entrée active du menu), None sur les pages générales ;
                   une loterie ajoute le bandeau 18+ sous le H1
    header_extra : lignes sous le H1 (sous-titre, « Mis à jour le »)
    footer_note  : liens/mentions propres à la page, affichés dans le pied de page
    scripts      : <script> en fin de page
    analytics    : False pour ne pas compter la page dans GoatCounter (pages « indisponible »)
    date_strip   : bandeau des jours/tirages voisins (date_strip_html), sous le H1
    aside        : colonne latérale ; None = colonne par défaut du jeu (aside_html), "" = aucune
    ads          : None = selon ads_allowed(game) ; False = aucune balise Google sur la page.
                   Les emplacements ne vont que sur les pages d'un jeu : après la solution ou le
                   ticket du tirage, en fin de contenu, en haut de la colonne (écrans larges) et,
                   pour les jeux de mots, avant l'introduction (petits écrans).
    """
    breadcrumb = ""
    m = _LEADING_BREADCRUMB.match(body)
    if m:
        breadcrumb = m.group(1) + "\n"
        body = body[m.end():]
    game_attr = f' data-game="{game}"' if game else ""
    main_cls = f"page {main_class}".strip()
    extra = f"\n{header_extra.strip()}" if header_extra.strip() else ""
    if date_strip.strip():
        extra += f"\n{date_strip.strip()}"
    if game in LOTTERY_KEYS:
        extra += f"\n{RESPONSIBLE_STRIP_HTML}"
    aside_block = aside_html(game) if aside is None else aside
    with_ads = ads_allowed(game, analytics) if ads is None else (ads and ads_allowed(game, analytics))
    slots = with_ads and game is not None
    if slots:
        body = insert_content_ad(body, ad_slot_html("contenu"))
        body = insert_top_ad(body, ad_slot_html("haut"))
        body = f"{body.rstrip()}\n{ad_slot_html('bas')}"
        if aside_block.strip():
            aside_block = f"{ad_slot_html('colonne')}\n{aside_block.strip()}"
    content = f'<div class="content">\n{body.strip()}\n</div>'
    page_head = f'<div class="page-head">\n{breadcrumb}  <h1>{h1.strip()}</h1>{extra}\n</div>'
    if aside_block.strip():
        # l'en-tête est dans la grille : sur grand écran, la colonne commence à la hauteur du titre
        content = (f'<div class="layout">\n{page_head}\n{content}\n'
                   f'<aside class="sidebar" aria-label="Pages {GAME_NAMES.get(game, "du site")}">\n'
                   f'{aside_block.strip()}\n</aside>\n</div>')
    else:
        content = f"{page_head}\n{content}"
    if slots and 'class="ad-slot' in content:
        scripts = f"{scripts.strip()}\n{ADS_LOADER_SCRIPT}"
    scripts_html = f"\n{scripts.strip()}" if scripts.strip() else ""
    analytics_tag = f"\n{GOATCOUNTER_TAG}" if analytics else ""
    if with_ads:
        analytics_tag += f"\n{ads_head_html()}"
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <link rel="icon" href="/favicon.svg" type="image/svg+xml">

{head.rstrip()}

  <link rel="stylesheet" href="{CSS_HREF}">{analytics_tag}
</head>
<body{game_attr}>
{site_header_html(game)}

<main id="contenu" class="{main_cls}">
{content}
</main>

{site_footer_html(footer_note, consent=with_ads)}{scripts_html}

</body>
</html>"""


def render_page(
    *,
    title: str,
    description: str,
    canonical: str,
    h1: str,
    body_html: str,
    breadcrumb: list[tuple[str, str]] | None = None,
    css_rel: str = "",  # obsolète : la feuille de style est servie en chemin absolu (CSS_HREF)
    subtitle: str | None = None,
    og_type: str = "website",
    jsonld: list[dict] | None = None,
    extra_head: str = "",
    footer_links: str = "",
    scripts: str = "",
    og_image: str = OG_IMAGE_DEFAULT,
    game: str | None = None,
) -> str:
    """Page standard construite à partir de ses métadonnées (keno, evergreen, indice, à-propos) ;
    le reste du gabarit vient de page_shell()."""
    jsonld_blocks: list[dict] = []
    if breadcrumb:
        jsonld_blocks.append(breadcrumb_jsonld(breadcrumb))
    if jsonld:
        jsonld_blocks.extend(jsonld)
    jsonld_html = "\n\n".join(
        '  <script type="application/ld+json">\n  '
        f'{json.dumps(block, ensure_ascii=False)}\n'
        '  </script>'
        for block in jsonld_blocks
    )
    head = f"""  <title>{title}</title>
  <meta name="description" content="{description}">
  <meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1">
  <link rel="canonical" href="{canonical}">
{FEED_LINK_TAG}
  <meta name="google-site-verification" content="KLhfwprI4hatb7c2RyrwsiYjulATuj0vJueDdJt0yLs">

  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:url" content="{canonical}">
  <meta property="og:image" content="{og_image}">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:locale" content="fr_FR">
  <meta property="og:site_name" content="Solutions du Jour">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title}">
  <meta name="twitter:description" content="{description}">
  <meta name="twitter:image" content="{og_image}">
{extra_head}
{jsonld_html}"""
    breadcrumb_nav = f"{breadcrumb_html(breadcrumb)}\n" if breadcrumb else ""
    subtitle_html = f'<p class="subtitle">{subtitle}</p>' if subtitle else ""
    note = '<p>Site non officiel — Généré automatiquement · <a href="' + SITE_URL + '/">Accueil</a></p>'
    if footer_links:
        note += f"\n<p>{footer_links}</p>"
    return page_shell(
        head=head,
        h1=h1,
        body=f"{breadcrumb_nav}<article>\n{body_html}\n</article>",
        game=game,
        header_extra=subtitle_html,
        footer_note=note,
        scripts=scripts,
    )


def atomic_write(path: Path, content: str) -> None:
    """Écriture atomique : écrit dans .tmp puis renomme."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def fetch_static_html(url: str, timeout: int = 15) -> str | None:
    """Télécharge une page HTML statique (sans JS rendering). Retourne le contenu ou None."""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0 (compatible; solution-du-jour/1.0)"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        print(f"   ⚠ fetch_static_html({url}) : {e}")
        return None


def jackpot_html(jackpot_won: bool | None, jackpot_winners: int, jackpot_amount: float | None) -> str:
    """Retourne le HTML du bloc jackpot pour Loto ou EuroMillions.
    Si jackpot_won is None, retourne ''. Si jackpot_amount est inconnu, affiche juste le statut.
    """
    if jackpot_won is None:
        return ""
    if jackpot_won:
        label = "gagnant" if jackpot_winners == 1 else "gagnants"
        status = (
            f'<span class="ok">'
            f'Jackpot remport\u00e9 \u2014 {jackpot_winners}\u202f{label}</span>'
        )
    else:
        status = '<span class="muted">Jackpot non remport\u00e9 \u2014 report\u00e9</span>'
    if jackpot_amount is not None:
        amount_str = f"{jackpot_amount:,.0f}".replace(",", "\u202f") + "\u202f\u20ac"
        return (
            f'      <p class="puzzle-meta mt-2">'
            f'Jackpot\u202f: <strong>{amount_str}</strong> \u00b7 {status}</p>'
        )
    return f'      <p class="puzzle-meta mt-2">{status}</p>'


def draw_history_facts(entries: list[dict], extra_key: str) -> dict[str, dict]:
    """Statistiques de chaque tirage calculées sur les tirages *antérieurs* uniquement —
    une page d'archive ne change donc jamais quand un nouveau tirage arrive.
    `entries` est trié DESC (comme load_all_archives) ; extra_key = "lucky_ball" (Loto,
    int) ou "stars" (EuroMillions, liste). Un seul passage chronologique → {date: facts}."""
    chrono = entries[::-1]
    counts: dict[str, dict[int, int]] = {"balls": {}, "extras": {}}
    last: dict[str, dict[int, tuple[int, str]]] = {"balls": {}, "extras": {}}
    combos: dict[frozenset, str] = {}
    facts: dict[str, dict] = {}
    for i, e in enumerate(chrono):
        extras = e[extra_key] if isinstance(e[extra_key], list) else [e[extra_key]]
        groups = {"balls": sorted(e["balls"]), "extras": extras}

        def info(kind: str, n: int) -> dict:
            seen = last[kind].get(n)
            return {"n": n, "count": counts[kind].get(n, 0),
                    "gap": i - seen[0] - 1 if seen else None, "last": seen[1] if seen else None}

        balls = groups["balls"]
        prev = chrono[i - 1] if i else None
        facts[e["date"]] = {
            "rank": i + 1,
            "first_date": chrono[0]["date"],
            "balls": [info("balls", n) for n in balls],
            "extras": [info("extras", n) for n in extras],
            "sum": sum(balls),
            "even": sum(1 for n in balls if n % 2 == 0),
            "consecutive": [(a, b) for a, b in zip(balls, balls[1:]) if b == a + 1],
            "combo_seen": combos.get(frozenset(balls)),
            "prev_date": prev["date"] if prev else None,
            "common_prev": sorted(set(balls) & set(prev["balls"])) if prev else [],
        }
        for kind, nums in groups.items():
            for n in nums:
                counts[kind][n] = counts[kind].get(n, 0) + 1
                last[kind][n] = (i, e["date"])
        combos.setdefault(frozenset(balls), e["date"])
    return facts


def draw_facts_html(f: dict | None, *, max_ball: int, extra_label: str, extra_cls: str,
                    extra_prefix: str = "") -> str:
    """Carte « Ce tirage en chiffres » des archives Loto/EuroMillions. Les liens pointent
    vers les autres pages d'archive du même dossier (URLs sans .html)."""
    if not f or f["rank"] < 2:
        return ""
    link = lambda d: f'<a href="{d}">{date_fr_short(date.fromisoformat(d))}</a>'
    plural = lambda n, one, many=None: f"{n} {(many or one + 's') if n > 1 else one}"

    def row(x: dict, cls: str, prefix: str = "") -> str:
        last_cell = link(x["last"]) if x["last"] else "jamais"
        gap_cell = str(x["gap"]) if x["gap"] is not None else "—"
        return (f'<tr><td><span class="{cls}">{prefix}{x["n"]}</span></td>'
                f'<td>{x["count"]}</td><td>{last_cell}</td><td>{gap_cell}</td></tr>')

    rows = "\n".join(row(x, "loto-ball loto-ball-sm") for x in f["balls"])
    rows += f'\n<tr><th colspan="4">{extra_label}</th></tr>\n'
    rows += "\n".join(row(x, extra_cls, extra_prefix) for x in f["extras"])

    n_balls = len(f["balls"])
    half = max_ball // 2
    low = sum(1 for x in f["balls"] if x["n"] <= half)
    mean = f"{n_balls * (max_ball + 1) / 2:g}".replace(".", ",")
    consecutive = ", ".join(f"{a}-{b}" for a, b in f["consecutive"]) or "aucun"
    common = ", ".join(map(str, f["common_prev"])) or "aucun numéro"
    previous = f["rank"] - 1
    combo = (f"déjà sortie le {link(f['combo_seen'])}" if f["combo_seen"]
             else f"jamais sortie lors des {previous} tirages précédents")

    known = [x for x in f["balls"] if x["gap"] is not None]
    highlight = ""
    if known:
        late = max(known, key=lambda x: x["gap"])
        freq = max(f["balls"], key=lambda x: x["count"])
        if late is freq:
            sentence = (f'Le <strong>{late["n"]}</strong> était à la fois le numéro le plus attendu de ce tirage '
                        f'({plural(late["gap"], "tirage")} d\'absence) et le plus souvent sorti jusque-là '
                        f'({plural(freq["count"], "sortie")}).')
        else:
            sentence = (f'Le numéro le plus attendu de ce tirage était le <strong>{late["n"]}</strong>, '
                        f'absent depuis {plural(late["gap"], "tirage")} ; le plus souvent sorti jusque-là, '
                        f'le <strong>{freq["n"]}</strong> ({plural(freq["count"], "sortie")}).')
        highlight = f'\n      <p class="mt-3">{sentence}</p>'

    return f"""    <div class="card">
      <h2>Ce tirage en chiffres</h2>
      <p class="fs-sm muted mb-3">
        Situation de chaque numéro <em>avant</em> ce tirage, calculée sur les {previous} tirages
        archivés depuis le {date_fr_short(date.fromisoformat(f["first_date"]))}.
        L'écart est le nombre de tirages consécutifs sans sortie.
      </p>
      <div class="table-scroll">
      <table class="facts-table">
        <thead><tr><th>Numéro</th><th>Sorties</th><th>Dernière sortie</th><th>Écart</th></tr></thead>
        <tbody>
{rows}
        </tbody>
      </table>
      </div>
      <ul class="list mt-3">
        <li>Somme des {n_balls} numéros : <strong>{f["sum"]}</strong> (moyenne théorique : {mean})</li>
        <li>{plural(f["even"], "numéro pair", "numéros pairs")} et {plural(n_balls - f["even"], "impair")} ·
            {plural(low, "numéro bas", "numéros bas")} (1-{half}) et {plural(n_balls - low, "haut")} ({half + 1}-{max_ball})</li>
        <li>Numéros consécutifs : {consecutive}</li>
        <li>En commun avec le tirage précédent ({link(f["prev_date"])}) : {common}</li>
        <li>Combinaison des {n_balls} numéros : {combo}</li>
      </ul>{highlight}
    </div>"""


def load_all_archives(archive_dir: Path, required_keys: list[str] | None = None) -> list[dict]:
    """
    Charge tous les fichiers JSON d'un dossier archive (pattern YYYY-MM-DD.json).
    Retourne une liste triée par date DESC.
    required_keys : clés JSON obligatoires (défaut : ["date", "word"]).
    """
    import json
    if required_keys is None:
        required_keys = ["date", "word"]
    entries = []
    if archive_dir.exists():
        for f in archive_dir.glob("????-??-??.json"):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if all(k in data for k in required_keys):
                    entries.append(data)
            except Exception:
                pass
    entries.sort(key=lambda x: x["date"], reverse=True)
    return entries


# ── Wiktionnaire / Wikipédia (définitions) ────────────────────────────────────

# User-Agent conforme à la policy Wikimedia (identifie l'app + contact)
_WIKI_UA = "SolutionDuJour/1.0 (https://solution-du-jour.fr; contact@solution-du-jour.fr)"


def _strip_accents(s: str) -> str:
    """Retire les diacritiques (ex. 'ÉLÉPHANT' -> 'ELEPHANT').
    Déplie aussi les ligatures œ/æ (non décomposées par NFD, ex. 'FŒTUS' -> 'FOETUS')."""
    s = (
        s.replace("œ", "oe").replace("Œ", "OE")
         .replace("æ", "ae").replace("Æ", "AE")
    )
    return "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )


def _extract_fr_definition(wt: str) -> str:
    """Extrait la première définition de la section française d'un wikitext Wiktionnaire.
    Retourne '' si la page n'a pas de section FR avec une vraie définition (ex. une page
    « variante typographique » qui ne fait que pointer vers une autre orthographe)."""
    m = re.search(r"==\s*\{\{langue\|fr\}\}\s*==", wt) or re.search(r"==\s*Français\s*==", wt)
    if not m:
        return ""
    rest = wt[m.end():]
    nxt = re.search(r"\n==\s*\{\{langue\|", rest)
    wt = rest[:nxt.start()] if nxt else rest
    # Première section de nature grammaticale, puis 1re ligne de définition « # … »
    pm = re.search(
        r"\{\{S\|(?:nom|adjectif|verbe|adverbe|nom commun|adjectif numéral|"
        r"préposition|pronom|interjection|conjonction)[^}]*\|fr[^}]*\}\}(.*?)"
        r"(?=\n=+\s*\{\{S\||\Z)",
        wt, re.S,
    )
    if not pm:
        return ""
    for line in pm.group(1).splitlines():
        if re.match(r"#\s*[^*:]", line):          # ligne de définition (pas exemple #* ni #:)
            d = _clean_wikitext(line[1:])
            if d:
                return d if d.endswith(".") else d + "."
    return ""


def _page_wikitext(title: str) -> str | None:
    """Récupère le wikitext brut d'une page Wiktionnaire, ou None si indisponible."""
    resp = None
    for attempt in range(3):
        resp = _session.get(
            "https://fr.wiktionary.org/w/api.php",
            params={"action": "parse", "format": "json", "prop": "wikitext",
                    "page": title, "redirects": 1},
            headers={"User-Agent": _WIKI_UA},
            timeout=10,
        )
        if resp.status_code != 429:
            break
        time.sleep(2 * (attempt + 1))
    if resp is None or resp.status_code != 200:
        return None
    data = resp.json()
    if "parse" not in data:
        return None
    return data["parse"]["wikitext"]["*"]


def _clean_wikitext(wt: str) -> str:
    """Nettoie le wikitext : retire images, notes, templates, liens, gras, HTML."""
    wt = re.sub(r"\[\[(?:Fichier|Image|File)\s*:(?:[^\[\]]|\[\[[^\[\]]*\]\])*\]\]", "", wt, flags=re.IGNORECASE)
    wt = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", wt, flags=re.S)
    wt = re.sub(r"\{\{(?:lien|w|ucf|nobr|l)\|([^{}|]*)[^{}]*\}\}", r"\1", wt)   # templates qui portent du texte
    wt = re.sub(r"\{\{[^{}]*\}\}", "", wt)                       # {{templates}}
    wt = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", wt)    # [[liens|texte]]
    wt = re.sub(r"'''?", "", wt)                                  # '''gras'''/''italique''
    wt = re.sub(r"<[^>]+>", "", wt)                               # balises HTML
    return re.sub(r"\s+", " ", wt).strip()


def wiktionary_resolve_title(word: str) -> str | None:
    """Résout le titre exact d'une page Wiktionnaire pour un mot MAJUSCULE SANS ACCENTS
    (ex. mots Sutom). Essaie d'abord `word.lower()` tel quel, puis une recherche avec
    accent-folding (ex. 'ELEPHANT' -> 'éléphant'). Retourne le titre trouvé ou None."""
    candidate = word.lower()
    resp = None
    for attempt in range(3):
        resp = _session.get(
            "https://fr.wiktionary.org/w/api.php",
            params={"action": "query", "format": "json", "titles": candidate},
            headers={"User-Agent": _WIKI_UA},
            timeout=10,
        )
        if resp.status_code != 429:
            break
        time.sleep(2 * (attempt + 1))
    if resp is not None and resp.status_code == 200:
        pages = resp.json().get("query", {}).get("pages", {})
        if any(pid != "-1" for pid in pages):
            # La page existe mais peut être une entrée d'une AUTRE langue portant
            # le même mot sans accent (ex. l'anglais "recent", qui renvoie vers
            # "récent" en français), ou une simple "variante typographique" sans
            # vraie définition (ex. "choeurs" -> pointeur vers "chœurs") — ne
            # l'accepter que si on peut en extraire une définition FR réelle.
            wt = _page_wikitext(candidate)
            if wt and _extract_fr_definition(wt):
                return candidate

    # Recherche avec accent-folding
    target = _strip_accents(candidate)
    resp = None
    for attempt in range(3):
        resp = _session.get(
            "https://fr.wiktionary.org/w/api.php",
            params={"action": "query", "list": "search", "format": "json",
                    "srsearch": candidate, "srlimit": 10},
            headers={"User-Agent": _WIKI_UA},
            timeout=10,
        )
        if resp.status_code != 429:
            break
        time.sleep(2 * (attempt + 1))
    if resp is None or resp.status_code != 200:
        return None
    for hit in resp.json().get("query", {}).get("search", []):
        title = hit.get("title", "")
        if title.lower() == candidate:
            continue  # déjà écarté ci-dessus (pas de section FR)
        if _strip_accents(title.lower()) == target:
            wt = _page_wikitext(title)
            if wt and _extract_fr_definition(wt):
                return title
    return None


def _wiktionary_definition(word: str) -> str:
    """Première définition française via le Wiktionnaire (action=parse wikitext)."""
    wt = _page_wikitext(word)
    if not wt:
        return ""
    return _extract_fr_definition(wt)


def fetch_definition(word: str, resolve_accents: bool = False) -> str:
    """Définition FR : Wiktionnaire d'abord (dictionnaire), Wikipédia en secours (noms propres).
    resolve_accents=True : le mot est MAJUSCULE SANS ACCENTS (ex. mots Sutom) — résout d'abord
    le titre exact de la page Wiktionnaire avant de la parser."""
    lookup = word
    if resolve_accents:
        resolved = wiktionary_resolve_title(word)
        if not resolved:
            return ""
        lookup = resolved
    try:
        d = _wiktionary_definition(lookup)
        if d:
            return d[:300]
    except Exception as e:
        print(f"   ⚠ Définition Wiktionnaire : {e}")
    if resolve_accents:
        # Pas de secours Wikipédia pertinent pour un mot commun Sutom sans page Wiktionnaire trouvée.
        return ""
    try:
        resp = _session.get(
            f"https://fr.wikipedia.org/api/rest_v1/page/summary/{word}",
            headers={"User-Agent": _WIKI_UA},
            timeout=10,
        )
        if resp.status_code == 200:
            extract = resp.json().get("extract", "").strip()
            if extract:
                idx = extract.find(". ")
                return extract[:idx + 1] if idx != -1 else extract[:300]
    except Exception as e:
        print(f"   ⚠ Définition Wikipedia : {e}")
    return ""
