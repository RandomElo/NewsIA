import psycopg2

from traitements.bdd.communs import generer_embedding
from traitements.bdd.rechercheVectorielle import rechercher_articles_similaires
from traitements.journal import log

ERREURS_BASE = (psycopg2.OperationalError, psycopg2.InterfaceError)

def rag_pour_cluster(topic: dict) -> dict:
    titre     = topic["title"]
    questions = topic["questions"]
    topic_id  = topic["id"]

    ids_vus          = set()
    articles_uniques = []

    # ── Recherche vectorielle normale ──────────────────────────────────────────
    for question in questions:
        embedding = generer_embedding(question)
        resultats = rechercher_articles_similaires(embedding)
        for article in resultats:
            if article["id"] not in ids_vus:
                ids_vus.add(article["id"])
                articles_uniques.append(article)

    articles_uniques.sort(key=lambda a: a["score"], reverse=True)

    return {
        "cluster_id": topic_id,
        "titre":      titre,
        "questions":  questions,
        "articles":   articles_uniques,
    }


def rag_pour_tous_les_clusters(analyse: dict, faits: set[str] = frozenset()) -> tuple[list[dict], list[str]]:
    """
    Recherche les articles de chaque sujet pas encore résumé (faits : identifiants déjà enregistrés).
    Retourne (résultats, identifiants des sujets en échec) : un échec n'arrête pas les autres.
    """
    topics           = {t["id"]: t for t in analyse["clusters"]}
    importance_order = analyse["importance_order"]

    resultats = []
    echecs = []
    for topic_id in importance_order:
        topic = topics.get(topic_id)
        if not topic or str(topic_id) in faits:
            continue

        try:
            resultat = rag_pour_cluster(topic)
        except ERREURS_BASE:
            raise  # base indisponible : le jour entier sera repris
        except Exception as e:
            log.error(f"[!] Recherche du sujet '{topic.get('title')}' impossible : {e}")
            echecs.append(str(topic_id))
            continue
        if topic.get("suite_de"):
            resultat["suite_de"] = topic["suite_de"]
        resultats.append(resultat)

    log.info(f"RAG : {len(resultats)} sujets, {sum(len(r['articles']) for r in resultats)} articles trouvés")
    return resultats, echecs