#!/usr/bin/env bash
# ping_healthchecks.sh — Signale à Healthchecks.io que la publication du jour est faite.
#
# Healthchecks.io envoie un e-mail si aucun signal n'arrive à l'heure prévue : contrairement à
# check-publication.yml, l'alerte marche aussi quand le Mac de prod est éteint ou hors ligne,
# et sans le retard des workflows planifiés de GitHub.
#
# Configuration (voir CRON.md) : fichier .healthchecks_env, jamais commité, contenant
#   HEALTHCHECKS_URL=https://hc-ping.com/<identifiant>
# Sans ce fichier, le script ne fait rien. Il n'échoue jamais : la sonde ne doit pas bloquer un run.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${HEALTHCHECKS_ENV_FILE:-$SCRIPT_DIR/.healthchecks_env}"
DOCS="${HEALTHCHECKS_DOCS:-$SCRIPT_DIR/docs}"

[ -f "$ENV_FILE" ] || exit 0
HEALTHCHECKS_URL=$(sed -n 's/^HEALTHCHECKS_URL=//p' "$ENV_FILE" | tail -1 | tr -d "\"' \r")
if [ -z "$HEALTHCHECKS_URL" ]; then
  echo "⚠️  .healthchecks_env sans HEALTHCHECKS_URL — sonde ignorée."
  exit 0
fi

TODAY_ISO=$(date '+%Y-%m-%d')
LATE=""
for GAME in cemantix sutom; do
  grep -q "\"date\": \"$TODAY_ISO\"" "$DOCS/$GAME/solution.json" 2>/dev/null || LATE="$LATE $GAME"
done

# /fail déclenche l'alerte tout de suite, sans attendre la fin du délai
SUFFIX=""
[ -n "$LATE" ] && SUFFIX="/fail"
if curl -fsS -m 10 --retry 3 -o /dev/null "$HEALTHCHECKS_URL$SUFFIX"; then
  if [ -n "$LATE" ]; then echo "Sonde Healthchecks : retard signalé (${LATE# })."; else echo "Sonde Healthchecks : publication OK."; fi
else
  echo "⚠️  Sonde Healthchecks injoignable."
fi
exit 0
