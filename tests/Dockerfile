# Environnement des tests Python, identique à l'image des traitements (Python 3.11, mêmes versions).
FROM python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d
RUN apt-get update && apt-get install -y --no-install-recommends git libatomic1 && rm -rf /var/lib/apt/lists/*
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
COPY traitements/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt
RUN python -m playwright install --with-deps chromium
COPY tests/traitements/requirements.txt /tmp/requirements-tests.txt
RUN pip install --no-cache-dir -r /tmp/requirements-tests.txt
# Le dépôt est monté en lecture seule et appartient à un autre utilisateur
RUN git config --system safe.directory /app
WORKDIR /app
