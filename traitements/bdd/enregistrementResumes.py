from traitements.bdd.connexion import get_connection
from traitements.journal import log
from traitements.periode import fin


def enregistrement_resumes(resumes: list[dict]) -> None:
    """
    Sauvegarde une liste de résumés en BDD.
    resumes : list[dict] — chaque dict { cluster_id, titre, resume, cluster_id_fk (optionnel), prix (optionnel),
               nb_articles_rss (optionnel), date_resume (optionnel, sinon la fin de fenêtre) }
    """
    if not resumes:
        return

    conn = get_connection()
    cursor = conn.cursor()
    try:
        # Une seule requête pour tous les résumés
        ligne = "(%s, %s, %s, %s, %s, %s, COALESCE(%s::timestamp, NOW()))"
        valeurs = []
        for r in resumes:
            valeurs += [r["cluster_id"], r["titre"], r["resume"], r.get("cluster_id_fk"), r.get("prix"),
                        r.get("nb_articles_rss"), r.get("date_resume") or fin()]
        cursor.execute(
            "INSERT INTO resumes (cluster_id, titre, resume, cluster_id_fk, prix, nb_articles_rss, date_resume) "
            "VALUES " + ", ".join([ligne] * len(resumes)),
            tuple(valeurs),
        )
        conn.commit()
    except Exception as e:
        log.error(f"[!] Erreur sauvegarde résumés : {e}")
        conn.rollback()
        raise  # main s'arrête avant de supprimer les articles
    finally:
        cursor.close()
        conn.close()