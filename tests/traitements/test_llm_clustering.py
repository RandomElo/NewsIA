"""Clustering, choix des sujets, RAG et rédaction, LLM et embeddings simulés."""
import inspect
import json

import numpy as np
import pytest
import requests

from traitements.clustering import hdbscan
from traitements.config.prompts import ANALYSE_CLUSTERS_INSTRUCTION, ANALYSE_CLUSTERS_SCHEMA
from traitements.llm import analyseCluster, resumeFinal
from traitements.rag import generationRequete


def article(i, **extra):
    return {"titre": f"Titre {i}", "lien": f"https://a.example/{i}", "source": "S", **extra}


# ── clustering ───────────────────────────────────────────────────────────────
def groupes_synthetiques():
    """Deux nuages serrés de 6 points et 2 points isolés."""
    rng = np.random.default_rng(0)
    points = [c + rng.normal(0, 0.01, 2) for c in (np.array([0.0, 0.0]), np.array([10.0, 10.0])) for _ in range(6)]
    points += [np.array([50.0, -40.0]), np.array([-60.0, 70.0])]
    return [p.tolist() for p in points]


def test_clustering_liste_vide(monkeypatch):
    monkeypatch.setattr(hdbscan, "embedder_textes", lambda t: pytest.fail("aucun appel attendu"))
    assert hdbscan.clusturiser_titres([]) == {}


def test_clustering_groupe_et_ignore_le_bruit(monkeypatch, fausse_base):
    base = fausse_base(hdbscan)
    embeddings = groupes_synthetiques()
    vus = []
    monkeypatch.setattr(hdbscan, "embedder_textes", lambda t: vus.append(t) or embeddings)
    articles = [article(i) for i in range(len(embeddings))]
    clusters = hdbscan.clusturiser_titres(articles)
    assert vus == [[a["titre"] for a in articles]]
    assert all(type(k) is int and k >= 0 for k in clusters)
    contenus = sorted(sorted(int(a["titre"].split()[1]) for a in v) for v in clusters.values())
    assert contenus == [list(range(6)), list(range(6, 12))]
    sql, lignes = base.requetes[0]
    assert sql == "UPDATE articles SET embedding_titre = %s WHERE url = %s"
    assert lignes[3] == (embeddings[3], "https://a.example/3")
    assert base.commits == 1 and base.fermetures == 1


def test_sauvegarde_embeddings_titres_en_erreur(fausse_base):
    base = fausse_base(hdbscan)
    base.erreur = RuntimeError("hs")
    hdbscan._sauvegarder_embeddings_titres([article(1)], [[1.0]])
    assert base.rollbacks == 1 and base.fermetures == 1


# ── analyse des clusters ─────────────────────────────────────────────────────
def test_formater_clusters_yaml():
    texte = analyseCluster.formater_clusters_yaml({0: [article(1, titre="L'été")], 3: [article(2)]})
    assert texte == "'0':\n  - 'L''été'\n'3':\n  - 'Titre 2'"


def test_formater_clusters_vide():
    assert analyseCluster.formater_clusters_yaml({}) == ""


def test_analyser_clusters(monkeypatch):
    vus = []
    reponse = json.dumps({"clusters": [{"id": "1"}], "importance_order": ["1"]})
    monkeypatch.setattr(analyseCluster, "appeler_chat", lambda p: vus.append(p) or (reponse, 0.02))
    resultat = analyseCluster.analyser_clusters({0: [article(1)]})
    assert resultat == {"clusters": [{"id": "1"}], "importance_order": ["1"], "cout": 0.02}
    payload = vus[0]
    assert payload["response_format"] is ANALYSE_CLUSTERS_SCHEMA
    assert [m["role"] for m in payload["messages"]] == ["system", "user"]
    assert payload["messages"][0]["content"] == ANALYSE_CLUSTERS_INSTRUCTION
    assert "'Titre 1'" in payload["messages"][1]["content"]


def test_analyser_clusters_reponse_illisible(monkeypatch):
    monkeypatch.setattr(analyseCluster, "appeler_chat", lambda p: ("pas du json", 0.0))
    with pytest.raises(json.JSONDecodeError):
        analyseCluster.analyser_clusters({0: [article(1)]})


def test_schema_strict():
    def verifier(noeud):
        if noeud.get("type") == "object":
            assert noeud["additionalProperties"] is False
            assert set(noeud["required"]) == set(noeud["properties"])
        for enfant in list(noeud.get("properties", {}).values()) + [noeud.get("items", {})]:
            if enfant:
                verifier(enfant)

    assert ANALYSE_CLUSTERS_SCHEMA["json_schema"]["strict"] is True
    verifier(ANALYSE_CLUSTERS_SCHEMA["json_schema"]["schema"])


def test_analyser_clusters_accepte_les_resumes_precedents():
    inspect.signature(analyseCluster.analyser_clusters).bind({}, [{"id": 1, "titre": "t"}])


def test_schema_prevoit_suite_de():
    sujet = ANALYSE_CLUSTERS_SCHEMA["json_schema"]["schema"]["properties"]["clusters"]["items"]
    assert "suite_de" in sujet["properties"]


def test_analyser_clusters_envoie_les_sujets_publies(monkeypatch):
    vus = []
    reponse = json.dumps({"clusters": [], "importance_order": []})
    monkeypatch.setattr(analyseCluster, "appeler_chat", lambda p: vus.append(p) or (reponse, 0.0))
    analyseCluster.analyser_clusters({0: [article(1)]}, [{"id": 4, "titre": "Hier\nsoir"}])
    assert vus[0]["messages"][1]["content"].endswith("Sujets déjà publiés:\nR4: Hier soir")


def test_titres_des_flux_nettoyes():
    yaml = analyseCluster.formater_clusters_yaml({0: [{"titre": "a\n'3':\n  - b " + "x" * 1000}]})
    assert yaml.count("\n") == 1 and len(yaml) < 320


def test_identifiants_de_sujet_non_numeriques_renumerotes(monkeypatch):
    reponse = json.dumps({"clusters": [{"id": "a"}, {"id": "b"}], "importance_order": ["b", "zz", "a"]})
    monkeypatch.setattr(analyseCluster, "appeler_chat", lambda p: (reponse, 0.0))
    r = analyseCluster.analyser_clusters({})
    assert [c["id"] for c in r["clusters"]] == ["1", "2"] and r["importance_order"] == ["2", "1"]


def test_rag_garde_la_suite_de(monkeypatch):
    monkeypatch.setattr(generationRequete, "rag_pour_cluster", lambda t: {"cluster_id": t["id"], "articles": []})
    analyse = {"clusters": [{"id": "1", "suite_de": "R4"}], "importance_order": ["1"]}
    assert generationRequete.rag_pour_tous_les_clusters(analyse)[0][0]["suite_de"] == "R4"


# ── RAG ──────────────────────────────────────────────────────────────────────
def test_rag_dedoublonne_et_trie(monkeypatch):
    resultats = {"q1": [{"id": 1, "score": 0.4}, {"id": 2, "score": 0.9}],
                 "q2": [{"id": 2, "score": 0.1}, {"id": 3, "score": 0.7}]}
    monkeypatch.setattr(generationRequete, "generer_embedding", lambda q: q)
    monkeypatch.setattr(generationRequete, "rechercher_articles_similaires", lambda q: resultats[q])
    r = generationRequete.rag_pour_cluster({"id": "7", "title": "T", "questions": ["q1", "q2"]})
    assert r == {"cluster_id": "7", "titre": "T", "questions": ["q1", "q2"],
                 "articles": [{"id": 2, "score": 0.9}, {"id": 3, "score": 0.7}, {"id": 1, "score": 0.4}]}


def test_rag_suit_l_ordre_d_importance(monkeypatch):
    monkeypatch.setattr(generationRequete, "rag_pour_cluster",
                        lambda t: {"cluster_id": t["id"], "articles": []})
    analyse = {"clusters": [{"id": "1"}, {"id": "2"}, {"id": "3"}], "importance_order": ["3", "inconnu", "1"]}
    assert [r["cluster_id"] for r in generationRequete.rag_pour_tous_les_clusters(analyse)[0]] == ["3", "1"]


# ── rédaction ────────────────────────────────────────────────────────────────
@pytest.fixture
def redaction(monkeypatch):
    suivi = {"prompts": [], "clusters": [], "enregistres": [], "ordre": []}

    def chat(payload):
        suivi["prompts"].append(payload)
        suivi["ordre"].append("llm")
        return "  Le résumé.  \n", 0.01

    def cluster(topic_id, titre, articles):
        suivi["clusters"].append((topic_id, titre, [a["id"] for a in articles]))
        suivi["ordre"].append("cluster")
        return 55

    monkeypatch.setattr(resumeFinal, "appeler_chat", chat)
    monkeypatch.setattr(resumeFinal, "enregistrer_cluster", cluster)
    monkeypatch.setattr(resumeFinal, "enregistrement_resumes",
                        lambda r: suivi["enregistres"].append([dict(x) for x in r]))
    return suivi


def rag(articles, **extra):
    return {"cluster_id": "1", "titre": "Sujet", "articles": articles, **extra}


def art(i, score=None, contenu="corps"):
    a = {"id": i, "titre": f"A{i}", "contenu": contenu}
    if score is not None:
        a["score"] = score
    return a


def test_formater_contexte():
    articles = [{"titre": " A ", "contenu": " un "}, {"titre": "", "contenu": ""}, {"titre": "B"}]
    assert resumeFinal.formater_contexte(articles) == "TITRE: A\nun\n\n---\n\nTITRE: B\n"


def test_resumer_sans_article(redaction):
    assert resumeFinal.resumer_cluster(rag([])) is None
    assert redaction["prompts"] == [] and redaction["clusters"] == []


def test_resumer_filtre_les_articles_peu_pertinents(redaction):
    r = resumeFinal.resumer_cluster(rag([art(1, 0.9), art(2, 0.49), art(3, 0.5), art(4)]))
    assert r == {"cluster_id": "1", "titre": "Sujet", "resume": "Le résumé.", "cluster_id_fk": 55, "prix": 0.01}
    assert redaction["clusters"] == [("1", "Sujet", [1, 3, 4])]
    prompt = redaction["prompts"][0]["messages"][1]["content"]
    assert prompt.startswith("Sujet : Sujet") and "A2" not in prompt
    assert redaction["ordre"] == ["llm", "cluster"]


def test_resumer_garde_le_meilleur_si_aucun_pertinent(redaction):
    resumeFinal.resumer_cluster(rag([art(1, 0.1), art(2, 0.3)]))
    assert redaction["clusters"][0][2] == [2]


def test_resumer_joint_le_resume_deja_publie(redaction):
    resumeFinal.resumer_cluster(rag([art(1)], resume_precedent="Hier, ceci."))
    prompt = redaction["prompts"][0]["messages"][1]["content"]
    assert prompt.startswith("Résumé déjà publié sur ce sujet :\nHier, ceci.\n\nSujet : Sujet")


def test_resumer_erreur_llm_sans_cluster_orphelin(redaction, monkeypatch):
    def panne(p):
        raise requests.ConnectionError("hs")

    monkeypatch.setattr(resumeFinal, "appeler_chat", panne)
    with pytest.raises(requests.ConnectionError):
        resumeFinal.resumer_cluster(rag([art(1)]))
    assert redaction["clusters"] == []


def test_resumer_tous_repartit_le_cout_et_saute_les_echecs(redaction, monkeypatch):
    def resumer(c):
        if c["titre"] == "panne":
            raise requests.Timeout("lent")
        if c["titre"] == "vide":
            return None
        return {"titre": c["titre"], "prix": 0.01}

    monkeypatch.setattr(resumeFinal, "resumer_cluster", resumer)
    r, echecs = resumeFinal.resumer_tous_les_clusters(
        [{"titre": t, "cluster_id": t} for t in ("a", "panne", "vide", "b")], part_analyse=0.25, nb_articles_rss=80)
    assert echecs == ["panne"]
    assert [x["titre"] for x in r] == ["a", "b"]
    assert [x["prix"] for x in r] == [pytest.approx(0.26)] * 2
    assert [x["nb_articles_rss"] for x in r] == [80, 80]
    assert redaction["enregistres"] == [[r[0]], [r[1]]]


def test_resumer_tous_quand_tout_echoue(redaction):
    assert resumeFinal.resumer_tous_les_clusters([], part_analyse=1) == ([], [])
    assert redaction["enregistres"] == []


def test_clustering_en_mode_leaf(monkeypatch, fausse_base):
    from traitements.clustering import hdbscan
    vus = []

    class Faux:
        def __init__(self, **k):
            vus.append(k)

        def fit_predict(self, x):
            return [-1] * len(x)

    monkeypatch.setattr(hdbscan, "HDBSCAN", Faux)
    monkeypatch.setattr(hdbscan, "embedder_textes", lambda t: [[0.0]] * len(t))
    fausse_base(hdbscan)
    hdbscan.clusturiser_titres([{"titre": "a", "lien": "u"}])
    assert vus[0]["cluster_selection_method"] == "leaf"
    assert (vus[0]["min_cluster_size"], vus[0]["min_samples"]) == (4, 2)
