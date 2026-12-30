"""
Fichiers d'état persistants (volume ./data, écrits par l'utilisateur des tâches) :
  etat/traitement.json        dernier résultat, lu par la supervision de l'hôte
  etat/analyse-<date>.json    avancement d'un jour, pour reprendre sans doublon ni repayer GPT
"""
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from traitements.periode import jour_de, maintenant_utc

DOSSIER_ETAT = Path(__file__).resolve().parents[1] / "data" / "etat"
CONSERVATION_JOURS = 30


def _ecrire_json(nom: str, contenu: dict) -> None:
    """Écriture atomique, lisible par l'utilisateur de l'hôte."""
    DOSSIER_ETAT.mkdir(parents=True, exist_ok=True)
    os.chmod(DOSSIER_ETAT, 0o755)
    provisoire = DOSSIER_ETAT / f".{nom}.tmp"
    provisoire.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")
    os.chmod(provisoire, 0o644)
    os.replace(provisoire, DOSSIER_ETAT / nom)


def ecrire_statut(statut: str, message: str, jour: date | None = None) -> None:
    """statut : "ok" ou "echec". jour : date de Paris traitée, par défaut celle en cours."""
    jour = jour or jour_de(maintenant_utc())
    _ecrire_json("traitement.json", {"date": jour.isoformat(), "statut": statut, "message": message})


def lire_jour(jour: date) -> dict:
    try:
        return json.loads((DOSSIER_ETAT / f"analyse-{jour.isoformat()}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ecrire_jour(jour: date, contenu: dict) -> None:
    nom = f"analyse-{jour.isoformat()}.json"
    _ecrire_json(nom, contenu)
    limite = f"analyse-{(datetime.now().date() - timedelta(days=CONSERVATION_JOURS)).isoformat()}.json"
    for ancien in DOSSIER_ETAT.glob("analyse-*.json"):
        if ancien.name < limite and ancien.name != nom:
            ancien.unlink(missing_ok=True)


def clore_jour(jour: date, etat: dict, abandon: str | None = None) -> None:
    """Marque le jour comme définitivement traité (ou abandonné) : plus aucun nouvel essai automatique."""
    reste = {k: v for k, v in etat.items() if k in ("fin", "essais")}
    if abandon:
        # L'analyse est gardée pour qu'un rattrapage à la main puisse compléter les sujets manquants
        reste = dict(etat, abandon=abandon)
    ecrire_jour(jour, dict(reste, termine=True))
