"""
Note l'échec d'un traitement dans data/etat/traitement.json (lu par la supervision de l'hôte)
et envoie une alerte Discord.
Usage (crontab) : python -m traitements.alerte "message"
Le webhook (DISCORD_WEBHOOK) est le même que celui du redémarrage hebdo du Pi
(commun/scripts/.env.discord, injecté par docker-compose). Sans lui, rien n'est envoyé.
"""
import os
import sys

import requests

from traitements.etat import ecrire_statut
from traitements.journal import log

LIMITE_DISCORD = 1500


def main() -> None:
    message = sys.argv[1] if len(sys.argv) > 1 else "Échec du traitement NewsIA"
    try:
        ecrire_statut("echec", message)
    except OSError as e:
        log.warning(f"État de supervision non écrit : {e}")
    webhook = os.getenv("DISCORD_WEBHOOK")
    if not webhook:
        log.warning("Pas de DISCORD_WEBHOOK, alerte non envoyée.")
        return
    try:
        requests.post(
            webhook,
            json={
                "username": "Raspberry Pi",
                "content": "@everyone",
                "allowed_mentions": {"parse": ["everyone"]},
                "embeds": [{"title": "NewsIA : problème", "description": message[:LIMITE_DISCORD], "color": 15158332}],
            },
            timeout=15,
        ).raise_for_status()
    except requests.RequestException as e:
        log.warning(f"Alerte Discord non envoyée : {e}")


if __name__ == "__main__":
    main()
