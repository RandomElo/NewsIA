import psycopg2

from traitements.bdd.enregistrementResumes import enregistrement_resumes
from traitements.bdd.enregistrementCluster import enregistrer_cluster
from traitements.llm.client import appeler_chat
from traitements.journal import log

ERREURS_BASE = (psycopg2.OperationalError, psycopg2.InterfaceError)

MODEL = "gpt-6-luna"
EFFORTS = "low"

SCORE_MIN = 0.5  # seuil sous lequel un article est jugé hors-sujet pour ce cluster

INSTRUCTION = """Tu es un journaliste de télévision francophone expert en synthèse d'actualité.
On te donne un sujet (titre) et une liste d'articles de presse sur ce sujet.
Tu dois produire un résumé clair, factuel et structuré en français.

Règles strictes :
1. Rédige uniquement en français, même si les articles sources sont dans d'autres langues.
2. Le résumé doit être COURT : entre 40 et 80 mots, 90 au maximum. Va à l'essentiel : le fait principal, un chiffre ou un acteur clé si utile, rien d'autre.
3. Les faits principaux d'abord, puis, seulement si c'est indispensable pour comprendre, une courte phrase de contexte ou de suite attendue ; l'enchaînement reste fluide et journalistique. N'utilise JAMAIS les mots "Contexte", "Perspective(s)", "Faits principaux" ou toute autre étiquette similaire comme préfixe, titre ou mot de liaison explicite. Le changement de partie doit se sentir naturellement dans le texte (ex: "Sur le fond, ...", "Cette affaire s'inscrit dans ...", "À l'avenir, ..."), jamais être annoncé par un label.
4. N'invente et ne force jamais de contexte ou de perspective si les articles sources n'en fournissent pas suffisamment : dans ce cas, reste concentré sur les faits plutôt que de remplir artificiellement chaque partie.
5. Pas de mise en forme (pas de titres, pas de bullets, pas de markdown).
6. Reste factuel, pas d'opinion personnelle.
7. Si les articles se contredisent, mentionne les deux versions.
8. Si les articles couvrent en réalité deux sujets distincts et clairement séparés (par exemple deux actualités technologiques différentes réunies sous le même thème), ne les mélange jamais dans un même paragraphe : traite chaque sujet dans son propre paragraphe très court, séparé par un saut de ligne (double retour à la ligne). N'ajoute pas de titre ou de label avant chaque paragraphe, seulement le saut de ligne.
9. Si un « Résumé déjà publié » est fourni, le lecteur l'a déjà lu. Avant d'écrire, repère dans les articles ce qui n'y figure pas encore : nouveaux faits, chiffres, décisions, déclarations, réactions. Le résumé ne parle que de cela. N'y remets aucun fait, chiffre ou citation déjà présent dans le résumé publié, sauf s'il a changé (dans ce cas, donne la nouvelle valeur). Une seule phrase de rappel du contexte est permise, la première. Dans ce cas, la règle 2 ne s'applique pas : la longueur suit la quantité de nouveau, de 20 mots si presque rien n'a changé à 80 mots au plus. Ne remplis jamais avec des faits déjà publiés."""


def formater_contexte(articles: list[dict]) -> str:
    """Concatène tous les articles RAG en un seul bloc texte."""
    blocs = []
    for article in articles:
        titre = article.get("titre", "").strip()
        contenu = article.get("contenu", "").strip()
        if titre or contenu:
            blocs.append(f"TITRE: {titre}\n{contenu}")
    return "\n\n---\n\n".join(blocs)


def resumer_cluster(cluster_rag: dict) -> dict | None:
    """
    Prend un cluster RAG { cluster_id, titre, questions, articles, resume_precedent (optionnel) }
    et retourne { cluster_id, titre, resume, cluster_id_fk, prix }.
    resume_precedent : texte du résumé déjà publié sur ce sujet, pour n'écrire que la suite.
    prix : coût en dollars de l'appel GPT qui a rédigé le résumé.
    """
    cluster_id = cluster_rag["cluster_id"]
    titre = cluster_rag["titre"]
    articles = cluster_rag["articles"]

    if not articles:
        log.warning(f"[!] Résumé '{titre}' : aucun article, ignoré")
        return None

    # Filtre unique : les articles peu pertinents sont écartés à la fois
    # du contexte envoyé au LLM et de la liaison enregistrée en BDD.
    articles_pertinents = [a for a in articles if a.get("score", 1) >= SCORE_MIN]
    if not articles_pertinents:
        articles_pertinents = [max(articles, key=lambda a: a.get("score", 0))]

    contexte = formater_contexte(articles_pertinents)
    prompt_user = f"""Sujet : {titre}

Articles :
{contexte}"""
    if cluster_rag.get("resume_precedent"):
        prompt_user = f"""Résumé déjà publié sur ce sujet :
{cluster_rag["resume_precedent"]}

{prompt_user}"""

    resume, cout = appeler_chat({
        "model": MODEL,
        "reasoning_effort": EFFORTS,
        "verbosity": "low",
        "messages": [
            {"role": "system", "content": INSTRUCTION},
            {"role": "user", "content": prompt_user}
        ]
    })

    resume = resume.strip()
    log.info(f"Résumé '{titre[:70]}' : {len(articles_pertinents)}/{len(articles)} articles, {cout:.4f} $")

    # Enregistré seulement une fois le résumé obtenu, pour ne pas laisser de cluster orphelin en BDD
    cluster_id_fk = enregistrer_cluster(cluster_id, titre, articles_pertinents)

    return {
        "cluster_id": cluster_id,
        "titre": titre,
        "resume": resume,
        "cluster_id_fk": cluster_id_fk,
        "prix": cout,
    }


def resumer_tous_les_clusters(rag_resultats: list[dict], part_analyse: float = 0,
                              nb_articles_rss: int | None = None) -> tuple[list[dict], list[str]]:
    """
    Résume chaque sujet dans l'ordre d'importance et enregistre chaque résumé dès qu'il est obtenu,
    pour qu'un nouvel essai ne refasse que les sujets manquants.
    part_analyse : part du coût de l'appel GPT de choix des sujets ajoutée au prix de chaque résumé,
    pour que la somme des prix corresponde au coût réel de la journée.
    nb_articles_rss : nombre d'articles RSS collectés qui ont servi au run, recopié sur chaque résumé.
    Retourne (résumés enregistrés, identifiants des sujets en échec).
    """
    resultats = []
    echecs = []
    for cluster_rag in rag_resultats:
        # Un sujet en échec (même après les retries) ne doit pas faire perdre les autres
        try:
            resume = resumer_cluster(cluster_rag)
            if not resume:
                continue
            resume["prix"] += part_analyse
            resume["nb_articles_rss"] = nb_articles_rss
            enregistrement_resumes([resume])
        except ERREURS_BASE:
            raise  # base indisponible : inutile de payer d'autres appels
        except Exception as e:
            log.error(f"[!] Résumé '{cluster_rag.get('titre')}' impossible : {e}")
            echecs.append(str(cluster_rag.get("cluster_id")))
            continue
        resultats.append(resume)
    return resultats, echecs
