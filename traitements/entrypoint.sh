#!/bin/bash
set -e

# cron ne transmet pas les variables d'environnement du conteneur (BDD_URL, LITELLM_PROXY_URL,
# etc.) : elles sont écrites, échappées par bash, dans un fichier que seul l'utilisateur des
# tâches peut lire, et que chaque ligne de la crontab charge.
FICHIER_ENV=/etc/newsia.env
rm -f "$FICHIER_ENV"
(umask 077; export -p | grep -vE '^declare -x (HOME|HOSTNAME|PWD|OLDPWD|SHLVL|TERM|no_proxy|NO_PROXY)=' > "$FICHIER_ENV")
chown "${UTILISATEUR_CRON:-newsia}" "$FICHIER_ENV"

echo "[entrypoint] Démarrage de cron (TZ=$(cat /etc/timezone))"
# Volume ./data (état des traitements) : créé par Docker en root, les tâches doivent y écrire
mkdir -p /app/data
chown -R "${UTILISATEUR_CRON:-newsia}" /app/data
cron

# Garde le conteneur au premier plan et fait remonter les logs des jobs
# dans 'docker logs'
exec tail -f /var/log/cron.log
