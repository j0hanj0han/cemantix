#!/usr/bin/env bash
# run_daily.sh — Résout Cémantix et pousse vers GitHub Pages
# Lancé automatiquement par launchd chaque matin (voir io.cemantix.daily.plist)
#
# Usage manuel : bash run_daily.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_FILE="$SCRIPT_DIR/run_daily.log"
PYTHON="$SCRIPT_DIR/venv/bin/python"

cd "$SCRIPT_DIR"

# Timeouts SSH : sans ça, une connexion qui décroche bloque git pull/push indéfiniment
# et launchd saute les runs suivants tant que celui-ci n'est pas terminé (incident du 12/09).
export GIT_SSH_COMMAND="ssh -o ConnectTimeout=30 -o ServerAliveInterval=15 -o ServerAliveCountMax=4"

# Watchdog : durée max du run (45 min), au-delà on tue le script et ses sous-processus.
MAX_RUNTIME=2700
MAIN_PID=$$
(
  sleep "$MAX_RUNTIME"
  trap '' TERM  # ne pas être tué par le pkill ci-dessous (on est enfant de MAIN_PID)
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') — ⛔ Timeout après ${MAX_RUNTIME}s, arrêt forcé ===" >> "$LOG_FILE"
  pkill -TERM -P "$MAIN_PID" || true
  kill -TERM "$MAIN_PID" || true
) >/dev/null 2>&1 &
WATCHDOG_PID=$!
trap 'pkill -P "$WATCHDOG_PID" 2>/dev/null; kill "$WATCHDOG_PID" 2>/dev/null; true' EXIT

{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') — Démarrage ==="

  # Espace disque : en dessous de ~1 Go, git peut planter en plein commit (incident du 12/10)
  FREE_KB=$(df -k "$SCRIPT_DIR" | awk 'NR==2 {print $4}')
  if [ "$FREE_KB" -lt 1048576 ]; then
    echo "⛔ Espace disque insuffisant ($((FREE_KB / 1024)) Mo libres) — run annulé."
    exit 1
  fi

  # Jeter les fichiers générés laissés par un run interrompu (incident du 12/10 : disque plein),
  # sinon git pull --rebase échoue à chaque run suivant.
  git checkout -- docs/ && git clean -fdq docs/

  # Récupère les éventuels commits distants avant de générer
  git pull --rebase origin main

  # Résolution + génération du site
  "$PYTHON" generate.py

  # Si Cémantix n'est pas à jour, réessayer une fois après 5 minutes
  TODAY_ISO=$(date '+%Y-%m-%d')
  CEMANTIX_JSON="$SCRIPT_DIR/docs/cemantix/solution.json"
  CEMANTIX_DATE=$("$PYTHON" -c "import json; print(json.load(open('$CEMANTIX_JSON')).get('date',''))" 2>/dev/null || echo "")
  if [ "$CEMANTIX_DATE" != "$TODAY_ISO" ]; then
    echo "⚠️  Cémantix non à jour ($CEMANTIX_DATE ≠ $TODAY_ISO) — nouvelle tentative dans 5 min…"
    sleep 300
    "$PYTHON" generate.py
  fi

  # Commit et push si des fichiers docs/ ont changé
  git add docs/
  if git diff --staged --quiet; then
    echo "Rien à commiter (solution déjà à jour)."
  else
    git commit -m "chore: solution $(date +'%Y-%m-%d') [skip ci]"
    git push
    echo "Pushé vers GitHub."

    # IndexNow : le commit "[skip ci]" empêche daily.yml (et donc son ping) de se déclencher,
    # donc on notifie IndexNow directement ici après le push.
    "$PYTHON" -c "import generate as g; g.ping_daily_indexnow()" || echo "⚠️  ping IndexNow ignoré (voir erreur ci-dessus)"
  fi

  # Sonde de publication (sans effet tant que .healthchecks_env n'existe pas)
  bash "$SCRIPT_DIR/ping_healthchecks.sh" || true

  # Post Reddit (Cémantix uniquement — Sutom désactivé par défaut)
  "$PYTHON" reddit_post.py || echo "⚠️  Reddit post ignoré (voir erreur ci-dessus)"

  echo "=== $(date '+%Y-%m-%d %H:%M:%S') — Terminé ==="
} >> "$LOG_FILE" 2>&1
