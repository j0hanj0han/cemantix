"""Régénère tout le HTML de docs/ à partir des données déjà présentes, sans réseau.

À lancer après un changement de gabarit (ex. refonte du thème), sur un main à jour juste après
le run quotidien : `regenerate_all` ne reconstruit un jeu de mots que si son solution.json est
daté du jour (Pédantix : du jour ou de la veille).

Couvre aussi les pages que `regenerate_all` ne touche pas : simulateurs Loto/EuroMillions
(normalement construits par `generate.main()`). Les images OG ne sont pas réécrites.

Usage : python tools/rebuild_html.py [AAAA-MM-JJ]
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import generate  # noqa: E402
from core import DOCS_DIR  # noqa: E402

WORD_GAMES = ("cemantix", "sutom", "tusmo", "wordle", "pedantix")


def main() -> int:
    today = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    stale = []
    for g in WORD_GAMES:
        p = DOCS_DIR / g / "solution.json"
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8")).get("date")
            if d != today.isoformat() and not (g == "pedantix" and d):
                stale.append(f"{g} ({d})")
    if stale:
        print(f"⚠ solution.json pas daté du {today} : {', '.join(stale)} — ces jeux ne seront pas régénérés.")

    data = generate.regenerate_all(today)

    from games.loto import generate_simulator_html as loto_sim_html
    from games.euromillions import generate_simulator_html as em_sim_html
    loto_sim_html()
    em_sim_html()
    print("✅ Simulateurs Loto + EuroMillions régénérés")

    missing = [k for k, v in data.items() if v is None]
    if missing:
        print(f"⚠ Jeux non régénérés : {', '.join(missing)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
