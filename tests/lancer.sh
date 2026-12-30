#!/bin/bash
# Lance toute la suite : API, traitements Python et appli mobile.
# - Le SQL réel tourne sur un Postgres + pgvector jetable (conteneur supprimé à la fin),
#   sans mot de passe et écoutant seulement sur 127.0.0.1. Jamais la base de production.
# - Les tests Python tournent dans tests/Dockerfile : même Python 3.11 et mêmes versions
#   que l'image des traitements, avec un utilisateur non root et la sandbox de Chromium.
# Les images elles-mêmes (construction et démarrage) : bash tests/images.sh
cd "$(dirname "$0")/.." || exit 1
image="${IMAGE_POSTGRES:-pgvector/pgvector:pg17}"
conteneur="newsia-tests-$$"
code=0

if ! docker image inspect "$image" >/dev/null 2>&1; then
    echo "Image $image absente, tests arrêtés. La récupérer : docker pull $image"
    exit 1
fi
docker build -q -t newsia-tests -f tests/Dockerfile . >/dev/null || exit 1

docker run -d --rm --name "$conteneur" -e POSTGRES_HOST_AUTH_METHOD=trust \
    -e POSTGRES_DB=newsia_test -p 127.0.0.1::5432 "$image" >/dev/null || exit 1
trap 'docker rm -f "$conteneur" >/dev/null 2>&1' EXIT
port=$(docker port "$conteneur" 5432/tcp | head -1 | cut -d: -f2)
pret=0
for _ in $(seq 60); do
    docker exec "$conteneur" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 && { pret=1; break; }
    sleep 0.5
done
[ "$pret" = 1 ] || { echo "Postgres ne démarre pas."; exit 1; }
export TEST_BDD_URL="postgres://postgres@127.0.0.1:$port/newsia_test"

seccomp=()
[ -f traitements/seccomp-chromium.json ] && seccomp=(--security-opt seccomp=traitements/seccomp-chromium.json)

echo "== API"; (cd api && npx vitest run) || code=1
echo "== Traitements"
docker run --rm --network host --user "$(id -u):$(id -g)" -e HOME=/tmp -e TEST_BDD_URL "${seccomp[@]}" \
    -v "$PWD:/app:ro" newsia-tests python -m pytest -p no:cacheprovider tests/traitements -q || code=1
echo "== Mobile"; (cd tests/mobile && npx vitest run) || code=1
exit $code
