#!/bin/bash
# Régénère requirements.txt (versions et empreintes) avec le Python de l'image (3.11).
# Sans argument, les versions déjà figées sont gardées ; --upgrade les monte toutes.
cd "$(dirname "$0")" || exit 1
image=$(sed -n 's/^FROM \(python:[^ ]*\).*/\1/p' Dockerfile | head -1)
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/w" -w /w "$image" sh -c '
    pip install -q --no-warn-script-location pip-tools &&
    python -m piptools compile -q --generate-hashes --strip-extras --no-header \
        --output-file requirements.txt requirements.in "$@"' sh "$@"
