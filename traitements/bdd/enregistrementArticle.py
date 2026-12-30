from traitements.bdd.connexion import get_connection
from traitements.bdd.communs import embedder_textes
from traitements.journal import log


def ajouter_articles_batch(articles: list[dict]) -> list[int]:
    if not articles:
        return []

    textes = [f"{a.get('titre', '')} {a.get('contenu', '')}" for a in articles]
    embeddings = embedder_textes(textes)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        # Un seul aller-retour pour tout le lot
        cursor.execute("""
            UPDATE articles AS a
            SET contenu = v.contenu, embedding = v.embedding::vector
            FROM unnest(%s::text[], %s::text[], %s::text[]) AS v(url, contenu, embedding)
            WHERE a.url = v.url
            RETURNING a.id
        """, (
            [a.get("url") for a in articles],
            [a.get("contenu") for a in articles],
            [str([float(x) for x in e]) for e in embeddings],
        ))
        ids = [ligne[0] for ligne in cursor.fetchall()]
        conn.commit()
        return ids
    except Exception as e:
        log.error(f"[!] Erreur update batch : {e}")
        conn.rollback()
        raise  # main s'arrête avant de supprimer les articles
    finally:
        cursor.close()
        conn.close()
