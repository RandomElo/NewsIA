FROM python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d

ENV TZ=Europe/Paris \
    DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# cron + tzdata + xvfb + libs runtime nécessaires à Chromium (Playwright)
RUN apt-get update && apt-get install -y --no-install-recommends \
        cron \
        tzdata \
        xvfb \
        xauth \
        ca-certificates \
        libatomic1 \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime \
    && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

RUN ln -s /usr/local/bin/python /usr/bin/python

# Dépendances Python
COPY traitements/requirements.txt ./traitements/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r traitements/requirements.txt

# Chromium + toutes ses libs système (playwright install --with-deps s'en charge)
RUN python -m playwright install --with-deps chromium

# Code de l'application
COPY traitements ./traitements

# Les tâches (et Chromium, avec sa sandbox) tournent sous cet utilisateur ; seul le démon
# cron reste root. storage/ reçoit le profil Chromium de ZoneBourse.
RUN useradd --create-home --shell /bin/bash newsia \
    && mkdir -p /app/storage /tmp/.X11-unix \
    && chmod 1777 /tmp/.X11-unix \
    && chown newsia /app/storage

# Crontab dédiée à ce conteneur
COPY traitements/crontab /etc/cron.d/traitements-cron
RUN chmod 0644 /etc/cron.d/traitements-cron \
    && touch /var/log/cron.log \
    && chown newsia /var/log/cron.log

COPY traitements/entrypoint.sh /entrypoint.sh
RUN chmod 0755 /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
