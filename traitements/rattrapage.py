"""
Rejoue le traitement d'un jour passé, quand celui de 23h50 a échoué.

Prend les articles collectés entre la veille 23h50 et ce jour-là 23h50 (heure de Paris),
comme l'aurait fait le cron, et enregistre les résumés à la date de ce jour.
Un jour déjà traité n'est jamais refait ; un jour incomplet reprend les sujets manquants.

    python -m traitements.rattrapage 2026-10-17    # un jour précis
    python -m traitements.rattrapage               # hier par défaut
    python -m traitements.rattrapage --essai       # hier, s'il est ouvré (cron de 01h30)
    python -m traitements.rattrapage --manquants   # jours ouvrés manquants des 5 derniers jours (06h30)
    python -m traitements.rattrapage --verifier    # les liste sans rien lancer ni écrire
"""
import argparse
import sys
from datetime import date, datetime, timedelta

from traitements import main
from traitements.bdd.resumesPrecedents import sujets_resumes_du_jour
from traitements.etat import clore_jour, ecrire_jour, ecrire_statut, lire_jour
from traitements.journal import log
from traitements.periode import PARIS, definir_fin, fin_de_fenetre
from traitements.verrou import verrou

PROFONDEUR_JOURS = 5
# Moins que cela : les articles du jour ne sont plus en base, il n'y a rien à rattraper
MIN_ARTICLES = 30


def aujourd_hui() -> date:
    return datetime.now(PARIS).date()


def situation(jour: date) -> str | None:
    """None si le jour n'est plus à traiter, sinon ce qui lui manque."""
    etat = lire_jour(jour)
    if etat.get("termine"):
        return None
    faits = sujets_resumes_du_jour(jour)
    if "analyse" in etat:
        return f"incomplet ({len(faits)} résumés)"
    return None if faits else "aucun résumé"


def jours_manquants() -> list[tuple[date, str]]:
    """Jours ouvrés des 5 derniers jours à rattraper, du plus ancien au plus récent."""
    jours = (aujourd_hui() - timedelta(days=n) for n in range(PROFONDEUR_JOURS, 0, -1))
    return [(j, s) for j in jours if j.weekday() < 5 and (s := situation(j))]


def traiter(jour: date) -> str:
    """Résultat de main.lancer pour ce jour, ou "sans_articles"."""
    etat = lire_jour(jour)
    if etat.get("termine"):
        log.info(f"{jour:%d/%m} déjà traité ou abandonné, rien à faire")
        return "deja"

    definir_fin(datetime.fromisoformat(etat["fin"]) if etat.get("fin") else fin_de_fenetre(jour))
    if "analyse" not in etat and not sujets_resumes_du_jour(jour):
        nb = len(main.recuperer_articles_bdd())
        if nb < MIN_ARTICLES:
            log.warning(f"[!] Rattrapage du {jour:%d/%m} abandonné : {nb} article(s) en base")
            clore_jour(jour, etat, abandon="pas d'articles")
            return "sans_articles"

    log.info(f"Rattrapage du {jour:%d/%m/%Y}")
    return main.lancer(f"NewsIA : résumés du {jour:%d/%m} prêts (rattrapage)")


def rattraper(jours: list[date]) -> bool:
    """Traite chaque jour, un échec n'arrêtant pas les suivants. Retourne False s'il y en a eu un."""
    reussis, sans_articles, echec = [], [], False
    for jour in jours:
        try:
            resultat = traiter(jour)
        except Exception:
            log.exception(f"[!] Rattrapage du {jour:%d/%m} en échec")
            echec = True
            continue
        if resultat == "ok":
            reussis.append(f"{jour:%d/%m}")
        elif resultat == "sans_articles":
            sans_articles.append(f"{jour:%d/%m}")
        elif resultat in ("incomplet", "abandon"):
            echec = True

    message = []
    if reussis:
        message.append(f"Résumés rattrapés : {', '.join(reussis)}")
    if sans_articles:
        # Des résumés sont définitivement perdus : c'est un échec, à signaler
        message.append(f"Abandonné faute d'articles : {', '.join(sans_articles)}")
        ecrire_statut("echec", ". ".join(message))
        return False
    if reussis and not echec:
        ecrire_statut("ok", ". ".join(message))
    return not echec


def _reouvrir(jour: date) -> None:
    """Un rattrapage demandé à la main relance un jour abandonné, sans refaire les résumés existants."""
    etat = lire_jour(jour)
    if etat.get("abandon"):
        etat.pop("abandon")
        etat.pop("termine", None)
        etat["essais"] = 0
        ecrire_jour(jour, etat)


def lancer_commande(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="traitements.rattrapage")
    parser.add_argument("jour", nargs="?", type=date.fromisoformat)
    groupe = parser.add_mutually_exclusive_group()
    groupe.add_argument("--essai", action="store_true")
    groupe.add_argument("--manquants", action="store_true")
    groupe.add_argument("--verifier", action="store_true")
    options = parser.parse_args(arguments)

    if options.verifier:
        manquants = jours_manquants()
        for jour, manque in manquants:
            print(f"{jour.isoformat()} : {manque}")
        if not manquants:
            print("Aucun jour à rattraper")
        return 0

    hier = aujourd_hui() - timedelta(days=1)
    jour = options.jour or hier
    if jour >= aujourd_hui():
        print(f"Le rattrapage ne concerne que les jours passés (reçu {jour}).", file=sys.stderr)
        return 2

    with verrou() as libre:
        if not libre:
            return 0
        if options.manquants:
            jours = [j for j, _ in jours_manquants()]
        elif options.essai:
            jours = [hier] if hier.weekday() < 5 and situation(hier) else []
        else:
            _reouvrir(jour)
            jours = [jour]
        return 0 if rattraper(jours) else 1


if __name__ == "__main__":
    try:
        sys.exit(lancer_commande(sys.argv[1:]))
    except Exception:
        log.exception("[!] Rattrapage impossible")
        sys.exit(1)
