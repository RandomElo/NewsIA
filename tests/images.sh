#!/bin/bash
# Construit les deux images et les démarre comme le ferait docker-compose.yml, avec de fausses
# valeurs : API hors root, cron lancé, tâche cron réelle exécutée hors root avec son
# environnement, journal remonté dans docker logs, Chromium (sandbox) sous xvfb-run.
# Rien n'est publié hors de 127.0.0.1 et aucun .env n'est lu. Compter deux à trois minutes.
cd "$(dirname "$0")/.." || exit 1
api="newsia-api-test-$$"
trt="newsia-traitements-test-$$"
code=0
trap 'docker rm -fv "$api" "$trt" >/dev/null 2>&1' EXIT

verifier() { # libellé, commande
    local libelle="$1"; shift
    if "$@" >/dev/null 2>&1; then echo "ok    $libelle"; else echo "ÉCHEC $libelle"; code=1; fi
}

docker build -q -t newsia-api:test -f api/Dockerfile . >/dev/null || exit 1
docker build -q -t newsia-traitements:test -f traitements/Dockerfile . >/dev/null || exit 1

# ── API ──
docker run -d --name "$api" --security-opt no-new-privileges:true --cap-drop ALL --memory 250m \
    -e BDD_URL=postgres://personne@127.0.0.1:1/rien -e PORT_EXPRESS=8100 \
    -p 127.0.0.1::8100 newsia-api:test >/dev/null || exit 1
adresse=$(docker port "$api" 8100/tcp | head -1)
for _ in $(seq 40); do curl -s -o /dev/null "http://$adresse/veille" && break; sleep 0.5; done
verifier "API : répond" curl -s -o /dev/null "http://$adresse/veille"
verifier "API : utilisateur non root" test "$(docker exec "$api" id -u)" != 0
verifier "API : sans X-Powered-By" bash -c "! curl -sI http://$adresse/veille | grep -qi x-powered-by"
verifier "API : nosniff" bash -c "curl -sI http://$adresse/veille | grep -qi 'x-content-type-options: nosniff'"
verifier "API : date invalide refusée" bash -c "[ \$(curl -s -o /dev/null -w '%{http_code}' http://$adresse/resumes/abc) = 400 ]"

# ── Traitements ──
# Valeur pleine de caractères pièges pour vérifier que cron la reçoit telle quelle
secret="a b\$HOME#c'd\"e"
docker run -d --name "$trt" --security-opt no-new-privileges:true \
    --security-opt seccomp=traitements/seccomp-chromium.json \
    --cap-drop ALL --cap-add CHOWN --cap-add SETUID --cap-add SETGID --cap-add SYS_CHROOT \
    --shm-size 512m --memory 1g -v /app/data -e "NTFY_TOPIC=$secret" newsia-traitements:test >/dev/null || exit 1
sleep 3
verifier "traitements : conteneur en marche" test "$(docker inspect -f '{{.State.Running}}' "$trt")" = true
verifier "traitements : cron lancé" docker exec "$trt" bash -c 'grep -qx cron /proc/[0-9]*/comm'
verifier "traitements : environnement protégé (600)" \
    test "$(docker exec "$trt" stat -c '%a %U' /etc/newsia.env 2>/dev/null)" = "600 newsia"
verifier "traitements : rien dans /etc/environment" bash -c "! docker exec $trt grep -q NTFY_TOPIC /etc/environment"
verifier "traitements : modules importables" docker exec -u newsia "$trt" \
    python -c "import traitements.main, traitements.veille, traitements.hebdo, traitements.rss.collecte"
verifier "traitements : état de supervision écrit hors root" docker exec -u newsia "$trt" \
    bash -c 'python -m traitements.alerte essai && grep -q echec /app/data/etat/traitement.json'

# Une vraie tâche cron, avec le même préfixe que la crontab du projet
prefixe=$(grep -m1 -oE 'newsia .*cd /app' traitements/crontab | sed 's/^newsia //')
docker exec -i "$trt" tee /etc/cron.d/zz-test >/dev/null <<EOF
SHELL=/bin/bash
* * * * * newsia $prefixe && xvfb-run -a python /tmp/essai.py >> /var/log/cron.log 2>&1
EOF
docker exec -i -u newsia "$trt" tee /tmp/essai.py >/dev/null <<'EOF'
import os
from playwright.sync_api import sync_playwright

print("ESSAI uid", os.getuid(), "env", os.environ.get("NTFY_TOPIC"), flush=True)
with sync_playwright() as pw:
    for headless in (True, False):  # False : ZoneBourse, sous xvfb
        navigateur = pw.chromium.launch(headless=headless, chromium_sandbox=True)
        page = navigateur.new_page()
        page.set_content("<p>charge</p>")
        print("ESSAI chromium", headless, page.inner_text("p"), flush=True)
        navigateur.close()
EOF
for _ in $(seq 100); do docker logs "$trt" 2>&1 | grep -q "ESSAI chromium False" && break; sleep 1; done
journal=$(docker logs "$trt" 2>&1)
verifier "traitements : tâche cron exécutée hors root" bash -c '[[ "$1" =~ "ESSAI uid "[1-9] ]]' _ "$journal"
verifier "traitements : environnement transmis tel quel" grep -qF "env $secret" <<<"$journal"
verifier "traitements : Chromium avec sandbox (headless)" grep -q "ESSAI chromium True charge" <<<"$journal"
verifier "traitements : Chromium avec sandbox sous xvfb-run" grep -q "ESSAI chromium False charge" <<<"$journal"
[ "$code" = 0 ] || docker logs "$trt" 2>&1 | tail -30
exit $code
