"""
Traitement quotidien. Chaque jour n'est traité qu'une fois : un nouvel essai reprend
l'analyse GPT gardée dans data/etat/ et ne fait que les sujets sans résumé.
"""
from traitements.bdd.connexion import get_connection
from traitements.clustering.hdbscan import clusturiser_titres
from traitements.llm.analyseCluster import analyser_clusters
from traitements.rss.rss import telecharger_et_enregistrer
from traitements.rag.generationRequete import rag_pour_tous_les_clusters
from traitements.llm.resumeFinal import resumer_tous_les_clusters, resumer_cluster
from traitements.bdd.enregistrementResumes import enregistrement_resumes
from traitements.bdd.rechercheVectorielle import recuperer_articles_zonebourse_du_jour
from traitements.bdd.resumesPrecedents import recuperer_resumes_recents, sujets_resumes_du_jour
from traitements.etat import clore_jour, ecrire_jour, ecrire_statut, lire_jour
from traitements.journal import log
from traitements.notification import envoyer_notification
from traitements.periode import definir_fin, fin, jour_de, maintenant_utc
from traitements.positions import bloc_positions
from traitements.verrou import verrou

import sys
import time
from datetime import datetime, timedelta

# cluster_id des résumés ZoneBourse (colonne entière ; 0 = bilan de la semaine)
CLUSTER_ZONEBOURSE = -1

# 23h50, 01h30, 06h30 et un dernier rattrapage : au-delà le jour est abandonné
ESSAIS_MAX = 4


def recuperer_articles_bdd() -> list[dict]:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT titre, url, source FROM articles
            WHERE embedding IS NULL
            AND date_ajout >= COALESCE(%s::timestamp, NOW()) - INTERVAL '24 hours'
            AND date_ajout < COALESCE(%s::timestamp, NOW())
        """, (fin(), fin()))
        return [
            {"titre": row[0], "lien": row[1], "source": row[2], "description": ""}
            for row in cursor.fetchall()
        ]
    finally:
        cursor.close()
        conn.close()


def nettoyer_articles_non_traites():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        # La fenêtre traitée, plus les restes trop vieux pour un rattrapage : les jours en échec
        # des 7 derniers jours et la collecte suivante gardent leurs articles
        cursor.execute("""
            DELETE FROM articles
            WHERE embedding IS NULL
            AND url NOT LIKE 'podcast://%%'
            AND date_ajout < COALESCE(%s::timestamp, NOW())
            AND (date_ajout >= COALESCE(%s::timestamp, NOW()) - INTERVAL '24 hours'
                 OR date_ajout < COALESCE(%s::timestamp, NOW()) - INTERVAL '7 days')
        """, (fin(), fin(), fin()))
        log.info(f"{cursor.rowcount} articles non retenus supprimés")
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def construire_cluster_force_zonebourse(articles: list[dict], resumes_precedents: list[dict]) -> dict | None:
    """
    Construit un cluster 'forcé' contenant tous les articles ZoneBourse du jour,
    sans passer par la recherche vectorielle (on les veut tous, pas une sélection).
    Le dernier tour d'horizon publié est joint pour que le résumé ne répète pas la veille.
    """
    if not articles:
        return None
    precedent = next((r for r in resumes_precedents if r["cluster_id"] == CLUSTER_ZONEBOURSE), None)
    return {
        "cluster_id": CLUSTER_ZONEBOURSE,
        "titre": "Tour d'horizon ZoneBourse",
        "questions": [],
        "articles": articles,
        "resume_precedent": precedent["resume"] if precedent else None,
    }


def joindre_resumes_precedents(rag_resultats: list[dict], resumes_precedents: list[dict]) -> None:
    """Ajoute à chaque sujet que GPT a marqué comme suite (suite_de = 'R<id>') le texte du résumé poursuivi."""
    par_id = {f"R{r['id']}": r["resume"] for r in resumes_precedents}
    for cluster in rag_resultats:
        cluster["resume_precedent"] = par_id.get(cluster.get("suite_de", ""))


def _analyser(resumes_precedents: list[dict]) -> dict:
    """Choix des sujets par GPT. Retourne ce qu'il faut garder pour reprendre sans le refaire."""
    articles_rss = recuperer_articles_bdd()
    log.info(f"{len(articles_rss)} articles collectés sur 24 h")

    clusters = clusturiser_titres(articles_rss)
    if not clusters:
        # Rien à garder : une analyse vide serait reprise telle quelle aux essais suivants
        raise RuntimeError("Aucun groupe d'articles, rien à résumer")
    # Une panne ici lève : on s'arrête avant de supprimer quoi que ce soit
    analyse = analyser_clusters(clusters, resumes_precedents)

    urls_selectionnees = set()
    for topic in analyse["clusters"]:
        for cid in topic["cluster_ids"]:
            # Le LLM peut inventer un numéro : on ignore ce qui ne désigne aucun cluster
            numero = int(cid) if str(cid).strip().isdigit() else None
            if numero not in clusters:
                log.warning(f"[!] Numéro de cluster inconnu ignoré : {cid!r}")
                continue
            for article in clusters[numero]:
                urls_selectionnees.add(article["lien"])

    return {
        "analyse": analyse,
        "articles": [a for a in articles_rss if a["lien"] in urls_selectionnees],
        "nb_articles_rss": len(articles_rss),
    }


def _resumer_zonebourse(resumes_precedents: list[dict], nb_articles_rss: int) -> tuple[list[dict], bool]:
    """Retourne (résumés enregistrés, échec). Un échec ZoneBourse ne fait pas perdre le reste."""
    try:
        articles_zb = recuperer_articles_zonebourse_du_jour()
        cluster = construire_cluster_force_zonebourse(articles_zb, resumes_precedents)
        resume = resumer_cluster(cluster) if cluster else None
        if not resume:
            return [], False
        # Mes positions qui ont fortement bougé, à la fin du tour d'horizon (jamais bloquant)
        positions, cout_positions = bloc_positions(jour_de(fin()), articles_zb)
        if positions:
            resume["resume"] = f"{resume['resume']}\n\n{positions}"
            resume["prix"] += cout_positions
        resume["nb_articles_rss"] = nb_articles_rss
        # Une seconde après les autres : l'API trie par date, le tour d'horizon reste en tête
        resume["date_resume"] = fin() + timedelta(seconds=1)
        enregistrement_resumes([resume])
        return [resume], False
    except Exception as e:
        log.error(f"[!] Résumé ZoneBourse impossible : {e}")
        return [], True


def _traiter(jour, etat: dict, titre_notification: str) -> bool:
    """Fait ce qui manque pour ce jour. Retourne False s'il reste des sujets en échec."""
    debut = time.monotonic()

    # Sujets des jours précédents : GPT écarte ceux qui n'ont pas de fait nouveau
    resumes_precedents = recuperer_resumes_recents()

    if "analyse" not in etat:
        etat.update(_analyser(resumes_precedents))
        ecrire_jour(jour, etat)
    else:
        log.info("Reprise : analyse GPT déjà faite pour ce jour")

    analyse = etat["analyse"]
    nb_articles_rss = etat["nb_articles_rss"]
    faits = sujets_resumes_du_jour(jour)
    resumes: list[dict] = []
    echecs: list[str] = []

    if any(str(t) not in faits for t in analyse["importance_order"]):
        telecharger_et_enregistrer(etat["articles"], {a["lien"] for a in etat["articles"]})
        rag_resultats, echecs = rag_pour_tous_les_clusters(analyse, faits)
        joindre_resumes_precedents(rag_resultats, resumes_precedents)
        part_analyse = analyse["cout"] / max(len(analyse["clusters"]), 1)
        resumes, echecs_resumes = resumer_tous_les_clusters(rag_resultats, part_analyse, nb_articles_rss)
        echecs += echecs_resumes

    if str(CLUSTER_ZONEBOURSE) not in faits:
        resumes_zb, echec_zb = _resumer_zonebourse(resumes_precedents, nb_articles_rss)
        resumes += resumes_zb
        if echec_zb:
            echecs.append("ZoneBourse")

    total = len(faits) + len(resumes)
    if echecs:
        log.error(f"[!] Traitement incomplet : {total} résumés, {len(echecs)} sujet(s) en échec")
        return False
    if not total:
        raise RuntimeError("Aucun résumé produit")

    nettoyer_articles_non_traites()
    clore_jour(jour, etat)

    cout_total = sum(r["prix"] for r in resumes)
    duree = int(time.monotonic() - debut)
    log.info(f"===== FIN : {total} résumés, {cout_total:.4f} $, {duree // 60} min {duree % 60:02d} s =====")

    cout_fr = f"{cout_total:.4f}".replace(".", ",")
    envoyer_notification(
        titre_notification,
        f"{total} résumés générés à partir de {nb_articles_rss} articles RSS.\n"
        f"Coût : {cout_fr} $\n"
        f"Durée : {duree // 60} min {duree % 60:02d} s",
        ["newspaper"],
    )
    return True


def lancer(titre_notification: str = "NewsIA : résumés du jour prêts") -> str:
    """
    Traite le jour de la fenêtre courante (fixée à maintenant si elle ne l'est pas).
    Retourne "ok", "incomplet" (sujets en échec), "deja" (jour déjà traité) ou
    "abandon" (trop d'essais). Une erreur bloquante est levée.
    """
    if fin() is None:
        definir_fin(maintenant_utc())
    jour = jour_de(fin())
    log.info(f"===== TRAITEMENT du {jour:%d/%m} =====")

    etat = lire_jour(jour)
    if etat.get("termine"):
        log.info("Jour déjà traité, rien à faire")
        return "deja"
    if "analyse" not in etat and sujets_resumes_du_jour(jour):
        # Sans l'analyse d'origine, impossible de savoir quels sujets manquent : on ne double rien
        log.warning("[!] Des résumés existent déjà pour ce jour sans analyse gardée : rien à faire")
        clore_jour(jour, etat)
        return "deja"

    if etat.get("fin"):
        definir_fin(datetime.fromisoformat(etat["fin"]))
    etat["fin"] = fin().isoformat()
    if etat.get("essais", 0) >= ESSAIS_MAX:
        log.error(f"[!] {ESSAIS_MAX} essais sans succès : jour abandonné")
        clore_jour(jour, etat, abandon="trop d'essais")
        return "abandon"
    # Compté avant de commencer, pour qu'un plantage brutal compte aussi
    etat["essais"] = etat.get("essais", 0) + 1
    ecrire_jour(jour, etat)

    return "ok" if _traiter(jour, etat, titre_notification) else "incomplet"


if __name__ == "__main__":
    with verrou() as libre:
        if not libre:
            sys.exit(0)
        try:
            resultat = lancer()
        except Exception:
            log.exception("[!] Traitement en échec")
            sys.exit(1)
        if resultat in ("incomplet", "abandon"):
            sys.exit(1)
        if resultat == "ok":
            ecrire_statut("ok", "Résumés du jour prêts", jour_de(fin()))
