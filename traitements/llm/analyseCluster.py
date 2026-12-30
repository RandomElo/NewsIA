import json
from traitements.config.prompts import ANALYSE_CLUSTERS_INSTRUCTION, ANALYSE_CLUSTERS_SCHEMA
from traitements.llm.client import appeler_chat
from traitements.journal import log

MODEL = "gpt-6-luna"
EFFORTS = "low"

LONGUEUR_TITRE = 300


def _titre_propre(titre: str) -> str:
    """Un titre vient d'un flux quelconque : une seule ligne et une longueur bornée."""
    return " ".join(str(titre).split())[:LONGUEUR_TITRE]


def formater_clusters_yaml(clusters: dict[int, list[dict]]) -> str:
    lignes = []
    for cluster_id, articles in clusters.items():
        lignes.append(f"'{cluster_id}':")
        for article in articles:
            titre_echappe = _titre_propre(article["titre"]).replace("'", "''")
            lignes.append(f"  - '{titre_echappe}'")
    return "\n".join(lignes)


def formater_precedents(resumes_precedents: list[dict]) -> str:
    return "\n".join(f"R{r['id']}: {_titre_propre(r['titre'])}" for r in resumes_precedents)


def _numeroter(resultat: dict) -> None:
    """Les identifiants de sujet finissent dans une colonne entière : renumérote ceux qui n'en sont pas."""
    sujets = resultat.get("clusters", [])
    if all(str(s.get("id", "")).isdigit() for s in sujets):
        return
    nouveaux = {s.get("id"): str(rang) for rang, s in enumerate(sujets, 1)}
    for sujet in sujets:
        sujet["id"] = nouveaux[sujet.get("id")]
    resultat["importance_order"] = [nouveaux[i] for i in resultat.get("importance_order", []) if i in nouveaux]


def analyser_clusters(clusters: dict[int, list[dict]], resumes_precedents: list[dict] | None = None) -> dict:
    """
    Envoie les clusters à GPT et retourne l'analyse structurée.
    resumes_precedents : sujets déjà publiés ; GPT écarte ceux sans fait nouveau et marque les suites (suite_de).
    Retourne un dict avec 'clusters', 'importance_order' et 'cout' (dollars).
    """
    contenu_utilisateur = formater_clusters_yaml(clusters)
    if resumes_precedents:
        contenu_utilisateur += "\n\nSujets déjà publiés:\n" + formater_precedents(resumes_precedents)

    contenu, cout = appeler_chat({
        "model": MODEL,
        "reasoning_effort": EFFORTS,
        "response_format": ANALYSE_CLUSTERS_SCHEMA,
        "messages": [
            {"role": "system", "content": ANALYSE_CLUSTERS_INSTRUCTION},
            {"role": "user", "content": contenu_utilisateur}
        ]
    })

    resultat = json.loads(contenu)
    _numeroter(resultat)
    resultat["cout"] = cout

    log.info(f"GPT : {len(resultat['clusters'])} sujets retenus ({cout:.4f} $)")

    return resultat
