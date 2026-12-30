"""
SQL réel sur un Postgres jetable (tests/lancer.sh) et chaîne du soir de bout en bout :
vrai clustering, vraies requêtes, LLM, téléchargement et notification simulés.
"""
import json
import runpy
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
import requests

from traitements import hebdo, main, periode, regenerer_embeddings, veille
from traitements.bdd import (communs, enregistrementArticle, enregistrementCluster, enregistrementResumes,
                             rechercheVectorielle, resumesPrecedents)
from traitements.llm import analyseCluster, client
from traitements.rss import rss


def il_y_a(**k):
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(**k)


def inserer(sql, titre, url, source="S", contenu=None, embedding=None, date=None):
    return sql("INSERT INTO articles (titre, url, source, contenu, embedding, date_ajout) "
               "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
               (titre, url, source, contenu, embedding, date or il_y_a(hours=1)))[0][0]


def urls(sql):
    return sorted(r[0] for r in sql("SELECT url FROM articles"))


def test_recuperer_articles_a_traiter(base_reelle):
    inserer(base_reelle, "neuf", "u1")
    inserer(base_reelle, "vieux", "u2", date=il_y_a(hours=25))
    inserer(base_reelle, "traité", "u3", embedding=[1.0])
    assert [a["lien"] for a in main.recuperer_articles_bdd()] == ["u1"]


def test_rattrapage_respecte_la_fenetre(base_reelle):
    inserer(base_reelle, "dans", "u1", date=datetime(2026, 1, 5, 10))
    inserer(base_reelle, "après", "u2", date=datetime(2026, 1, 5, 23))
    inserer(base_reelle, "avant", "u3", date=datetime(2026, 1, 4, 20))
    periode.definir_fin(datetime(2026, 1, 5, 22, 50))
    assert [a["lien"] for a in main.recuperer_articles_bdd()] == ["u1"]
    main.nettoyer_articles_non_traites()
    assert urls(base_reelle) == ["u2"]


def test_nettoyage(base_reelle):
    inserer(base_reelle, "a", "u1")
    inserer(base_reelle, "b", "u2", embedding=[1.0])
    inserer(base_reelle, "c", "podcast://x")
    main.nettoyer_articles_non_traites()
    assert urls(base_reelle) == ["podcast://x", "u2"]


def test_mise_a_jour_des_articles(base_reelle, monkeypatch):
    i = inserer(base_reelle, "a", "u1")
    monkeypatch.setattr(enregistrementArticle, "embedder_textes", lambda t: [[0.5, 0.5], [1.0, 0.0]])
    ids = enregistrementArticle.ajouter_articles_batch(
        [{"titre": "a", "url": "u1", "contenu": "texte"}, {"titre": "x", "url": "inconnue", "contenu": "y"}])
    assert ids == [i]
    assert base_reelle("SELECT contenu, embedding::real[] FROM articles") == [("texte", [0.5, 0.5])]


def test_recherche_et_zonebourse(base_reelle):
    inserer(base_reelle, "proche", "u1", embedding=[1.0, 0.0], contenu="c")
    inserer(base_reelle, "loin", "u2", embedding=[0.0, 1.0], contenu="c")
    inserer(base_reelle, "vieux", "u3", embedding=[1.0, 0.0], date=il_y_a(hours=30))
    inserer(base_reelle, "zb", "u4", source="ZoneBourse - Une", contenu="c")
    inserer(base_reelle, "zb sans contenu", "u5", source="ZoneBourse - Une")
    r = rechercheVectorielle.rechercher_articles_similaires([1.0, 0.0])
    assert [a["titre"] for a in r] == ["proche", "loin"]
    assert r[0]["score"] == pytest.approx(1.0) and r[1]["score"] == pytest.approx(0.0)
    assert set(r[0]) == {"id", "titre", "contenu", "source", "date_ajout", "score"}
    assert [a["titre"] for a in rechercheVectorielle.recuperer_articles_zonebourse_du_jour()] == ["zb"]


def test_cluster_resumes_et_historique(base_reelle):
    a = inserer(base_reelle, "a", "u1")
    fk = enregistrementCluster.enregistrer_cluster("1", "Sujet", [{"id": a}, {"id": a}])
    assert base_reelle("SELECT cluster_id, article_id FROM cluster_articles") == [(fk, a)]
    enregistrementResumes.enregistrement_resumes([
        {"cluster_id": "1", "titre": "T", "resume": "R", "cluster_id_fk": fk, "prix": 0.1, "nb_articles_rss": 3}])
    base_reelle("INSERT INTO resumes (cluster_id, titre, resume, date_resume) VALUES "
                "(0, 'bilan', 'x', %s), (2, 'vieux', 'x', %s)", (il_y_a(hours=2), il_y_a(days=4)))
    recents = resumesPrecedents.recuperer_resumes_recents()
    assert [r["titre"] for r in recents] == ["T"]
    assert set(recents[0]) == {"id", "cluster_id", "titre", "resume", "date_resume"}


def test_hebdo_sql(base_reelle):
    base_reelle("INSERT INTO resumes (cluster_id, titre, resume, date_resume) VALUES "
                "(1, 'a', 'x', '2000-01-01'), (1, 'b', 'x', %s), (0, 'bilan', 'x', %s)",
                (il_y_a(days=1), il_y_a(days=1)))
    r = hebdo.recuperer_resumes_semaine()
    assert [x["titre"] for x in r] == ["b"]
    assert r[0]["date_paris"]
    identifiant = hebdo.enregistrer_cluster_hebdo("Bilan")
    assert base_reelle("SELECT topic_id, titre FROM clusters WHERE id = %s", (identifiant,)) == [(0, "Bilan")]


def test_collecte_sql(base_reelle, monkeypatch):
    inserer(base_reelle, "déjà", "u1")
    monkeypatch.setattr(rss, "recuperer_articles_du_jour", lambda: [
        {"titre": "déjà", "lien": "u1", "source": "S"},
        {"titre": "neuf", "lien": "u2", "source": "S"},
        {"titre": "zb", "lien": "u3", "source": "ZoneBourse - Une", "contenu": "c"}])
    monkeypatch.setattr(communs, "embedder_textes", lambda t: [[1.0]])
    runpy.run_module("traitements.rss.collecte", run_name="__main__")
    runpy.run_module("traitements.rss.collecte", run_name="__main__")
    assert base_reelle("SELECT nb_articles_flux, nb_nouveaux FROM collectes ORDER BY id") == [(3, 2), (3, 0)]
    assert urls(base_reelle) == ["u1", "u2", "u3"]


def test_veille_sql(base_reelle):
    creer = getattr(veille, "creer_table", lambda: None)  # sinon la table vient des migrations
    creer()
    creer()
    article = {"url": "u1", "titre": "T", "description": "d", "source": "S", "date": il_y_a(hours=1)}
    vieux = {**article, "url": "u0", "date": il_y_a(days=40)}
    ecarte = {**article, "url": "u2"}
    veille.enregistrer([article, vieux], [ecarte])
    veille.enregistrer([{**article, "titre": "autre"}], [])
    assert base_reelle("SELECT url, titre, statut FROM veille_articles ORDER BY url") == [
        ("u1", "autre", "retenu"), ("u2", "T", "ecarte")]
    assert veille.urls_connues(["u1", "u2", "u9"]) == {"u1", "u2"}


def test_regenerer_sql(base_reelle, monkeypatch):
    inserer(base_reelle, "a", "u1", contenu="texte")
    inserer(base_reelle, "b", "u2")
    monkeypatch.setattr(regenerer_embeddings, "embedder_textes", lambda t: [[2.0] for _ in t])
    regenerer_embeddings.main()
    assert base_reelle("SELECT url, embedding::real[] FROM articles ORDER BY url") == [("u1", [2.0]), ("u2", None)]


@pytest.mark.xfail(reason="BUG M2 : cluster_id 'zonebourse-force' texte dans une colonne entière", strict=True)
def test_resume_zonebourse_enregistre(base_reelle):
    cluster = main.construire_cluster_force_zonebourse([{"id": 1}], [])
    enregistrementResumes.enregistrement_resumes([
        {"cluster_id": cluster["cluster_id"], "titre": "T", "resume": "R"}])
    assert base_reelle("SELECT count(*) FROM resumes") == [(1,)]


# ── chaîne du soir de bout en bout ───────────────────────────────────────────
SUJETS = {"energie": [1.0, 0.0, 0.0], "espace": [0.0, 1.0, 0.0], "sante": [0.0, 0.0, 1.0]}


class Reponse:
    def __init__(self, corps, entetes=None):
        self.corps, self.headers = corps, entetes or {}

    def json(self):
        return self.corps

    def raise_for_status(self):
        pass


@pytest.fixture
def monde(base_reelle, monkeypatch):
    """Articles collectés le jour même, LiteLLM, sites web et ntfy simulés."""
    rng = np.random.default_rng(1)
    for sujet in ("energie", "espace"):
        for i in range(6):
            inserer(base_reelle, f"{sujet} {i}", f"https://exemple.org/{sujet}/{i}")
    inserer(base_reelle, "sante isolé", "https://exemple.org/sante/0")

    def vecteur(texte):
        base = next((v for k, v in SUJETS.items() if k in texte.lower()), [1.0, 1.0, 1.0])
        return (np.array(base) + rng.normal(0, 0.005, 3)).tolist()

    def post(url, json=None, timeout=None):
        if url.endswith("embeddings"):
            return Reponse({"data": [{"embedding": vecteur(t)} for t in json["input"]]})
        cout = {"x-litellm-response-cost": "0.01"}
        utilisateur = json["messages"][1]["content"]
        if "response_format" in json:
            sujets, courant, numero = [], None, None
            for ligne in utilisateur.splitlines():
                if ligne.startswith("'"):
                    numero = ligne.strip("':")
                elif ligne.startswith("  - ") and numero is not None:
                    theme = "energie" if "energie" in ligne else "espace"
                    sujets.append({"id": str(len(sujets) + 1), "title": f"Sujet {theme}", "cluster_ids": [numero],
                                   "questions": [f"question {theme}"], "suite_de": ""})
                    numero = None
            contenu = __import__("json").dumps(
                {"clusters": sujets, "importance_order": [s["id"] for s in sujets]})
        else:
            contenu = f"Résumé de {utilisateur.splitlines()[0]}"
        return Reponse({"choices": [{"message": {"content": contenu}}]}, cout)

    notifications = []
    monkeypatch.setattr(client._session, "post", post)
    monkeypatch.setattr(rss, "telecharger_html", lambda u, cache=None: u)
    monkeypatch.setattr(rss, "_extraire_texte", lambda u, h: f"contenu {u.split('/')[-2]}")
    monkeypatch.setattr(main, "envoyer_notification", lambda *a: notifications.append(a))
    return base_reelle, notifications


@pytest.fixture
def analyse_toleree(monkeypatch):
    """Contourne le bug C1 tant qu'il existe, sans masquer la version corrigée."""
    reelle = analyseCluster.analyser_clusters
    import inspect
    if len(inspect.signature(reelle).parameters) == 1:
        monkeypatch.setattr(main, "analyser_clusters", lambda c, p=None: reelle(c))


def verifier_publication(sql, notifications):
    resumes = sql("SELECT r.titre, r.resume, r.prix, r.nb_articles_rss, count(ca.article_id) FROM resumes r "
                  "JOIN cluster_articles ca ON ca.cluster_id = r.cluster_id_fk GROUP BY r.id ORDER BY r.titre")
    assert [r[0] for r in resumes] == ["Sujet energie", "Sujet espace"]
    assert all(r[1].startswith("Résumé de Sujet") and r[3] == 13 for r in resumes)
    assert sum(r[2] for r in resumes) == pytest.approx(0.03)
    assert all(r[4] >= 1 for r in resumes)
    assert sql("SELECT count(*) FROM articles WHERE embedding IS NULL") == [(0,)]
    assert sql("SELECT count(*) FROM articles WHERE url LIKE '%%/sante/%%'") == [(0,)]
    assert len(notifications) == 1 and "2 résumés" in notifications[0][1]


def test_chaine_du_soir(monde, analyse_toleree):
    sql, notifications = monde
    main.lancer()
    verifier_publication(sql, notifications)


def test_chaine_du_soir_panne_llm_ne_supprime_rien(monde, analyse_toleree, monkeypatch):
    sql, notifications = monde
    normal = client._session.post

    def post(url, **k):
        if url.endswith("chat/completions"):
            raise requests.ConnectionError("hs")
        return normal(url, **k)

    monkeypatch.setattr(client._session, "post", post)
    with pytest.raises(SystemExit):
        main.lancer()
    assert sql("SELECT count(*) FROM articles") == [(13,)]
    assert sql("SELECT count(*) FROM resumes") == [(0,)]
    assert notifications == []


@pytest.mark.xfail(reason="BUG C1 : le traitement du soir lève TypeError", strict=True, raises=TypeError)
def test_chaine_du_soir_sans_contournement(monde):
    main.lancer()
