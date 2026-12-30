"""Accès à la base avec une connexion simulée : paramètres, transactions, fermeture."""
from datetime import datetime

import pytest

from traitements import periode
from traitements.bdd import (connexion, enregistrementArticle, enregistrementCluster,
                             enregistrementResumes, rechercheVectorielle, resumesPrecedents)

FIN = datetime(2026, 1, 5, 22, 50)


def test_connexion_utilise_bdd_url(monkeypatch):
    vus = []
    monkeypatch.setattr(connexion, "DB_URL", "postgres://test@127.0.0.1:1/x")
    monkeypatch.setattr(connexion.psycopg2, "connect", lambda u: vus.append(u) or "conn")
    assert connexion.get_connection() == "conn"
    assert vus == ["postgres://test@127.0.0.1:1/x"]


# ── articles ─────────────────────────────────────────────────────────────────
def test_batch_vide_sans_connexion(fausse_base, monkeypatch):
    base = fausse_base(enregistrementArticle)
    monkeypatch.setattr(enregistrementArticle, "embedder_textes", lambda t: pytest.fail("inutile"))
    assert enregistrementArticle.ajouter_articles_batch([]) == []
    assert base.ouvertures == 0


def test_batch_met_a_jour_par_url(fausse_base, monkeypatch):
    base = fausse_base(enregistrementArticle)
    textes = []
    monkeypatch.setattr(enregistrementArticle, "embedder_textes", lambda t: textes.extend(t) or [[1.0], [2.0]])
    base.unes = [(7,), None]
    ids = enregistrementArticle.ajouter_articles_batch(
        [{"titre": "A", "contenu": "ca", "url": "u1"}, {"titre": "B", "contenu": "cb", "url": "u2"}])
    assert ids == [7]
    assert textes == ["A ca", "B cb"]
    assert [p for _, p in base.requetes] == [("ca", [1.0], "u1"), ("cb", [2.0], "u2")]
    assert base.commits == 1 and base.fermetures == 1


def test_batch_en_erreur(fausse_base, monkeypatch):
    base = fausse_base(enregistrementArticle)
    monkeypatch.setattr(enregistrementArticle, "embedder_textes", lambda t: [[1.0]])
    base.erreur = RuntimeError("hs")
    try:
        enregistrementArticle.ajouter_articles_batch([{"url": "u"}])
    except RuntimeError:
        pass  # acceptable après la correction M1
    assert base.rollbacks == 1 and base.fermetures == 1


# ── clusters ─────────────────────────────────────────────────────────────────
def test_cluster_sans_article(fausse_base):
    base = fausse_base(enregistrementCluster)
    assert enregistrementCluster.enregistrer_cluster("1", "T", []) is None
    assert base.ouvertures == 0


def test_cluster_et_liaisons(fausse_base):
    base = fausse_base(enregistrementCluster)
    base.unes = [(42,)]
    periode.definir_fin(FIN)
    r = enregistrementCluster.enregistrer_cluster("3", "T", [{"id": 1}, {"id": 1}, {"id": 2}, {"titre": "sans id"}])
    assert r == 42
    assert base.requetes[0][1] == ("3", "T", FIN)
    assert sorted(base.requetes[1][1]) == [(42, 1), (42, 2)]
    assert "ON CONFLICT DO NOTHING" in base.requetes[1][0]
    assert base.commits == 1


def test_cluster_en_erreur_annule(fausse_base):
    base = fausse_base(enregistrementCluster)
    base.erreur = RuntimeError("hs")
    try:
        assert enregistrementCluster.enregistrer_cluster("1", "T", [{"id": 1}]) is None
    except RuntimeError:
        pass
    assert base.rollbacks == 1 and base.commits == 0 and base.fermetures == 1


@pytest.mark.xfail(reason="BUG M1 : erreur d'enregistrement du cluster avalée", strict=True)
def test_cluster_en_erreur_remonte(fausse_base):
    fausse_base(enregistrementCluster).erreur = RuntimeError("hs")
    with pytest.raises(RuntimeError):
        enregistrementCluster.enregistrer_cluster("1", "T", [{"id": 1}])


# ── résumés ──────────────────────────────────────────────────────────────────
def resume(**extra):
    return {"cluster_id": 1, "titre": "T", "resume": "R", **extra}


def test_resumes_liste_vide(fausse_base):
    base = fausse_base(enregistrementResumes)
    enregistrementResumes.enregistrement_resumes([])
    assert base.ouvertures == 0


def test_resumes_champs_optionnels(fausse_base):
    base = fausse_base(enregistrementResumes)
    enregistrementResumes.enregistrement_resumes([resume(), resume(cluster_id_fk=3, prix=0.2, nb_articles_rss=9)])
    assert base.requetes[0][1] == (1, "T", "R", None, None, None, None)
    assert base.requetes[1][1] == (1, "T", "R", 3, 0.2, 9, None)
    assert base.commits == 1 and base.fermetures == 1


def test_resumes_date_de_rattrapage(fausse_base):
    base = fausse_base(enregistrementResumes)
    periode.definir_fin(FIN)
    enregistrementResumes.enregistrement_resumes([resume()])
    assert base.requetes[0][1][-1] == FIN


def test_resumes_en_erreur_annule(fausse_base):
    base = fausse_base(enregistrementResumes)
    base.erreur = RuntimeError("hs")
    try:
        enregistrementResumes.enregistrement_resumes([resume()])
    except RuntimeError:
        pass
    assert base.rollbacks == 1 and base.commits == 0 and base.fermetures == 1


@pytest.mark.xfail(reason="BUG M1 : erreur avalée, main.py supprime ensuite les articles", strict=True)
def test_resumes_en_erreur_remontent(fausse_base):
    fausse_base(enregistrementResumes).erreur = RuntimeError("hs")
    with pytest.raises(RuntimeError):
        enregistrementResumes.enregistrement_resumes([resume()])


# ── lectures ─────────────────────────────────────────────────────────────────
def test_recherche_vectorielle(fausse_base):
    base = fausse_base(rechercheVectorielle)
    base.colonnes, base.lignes = ["id", "score"], [(1, 0.9)]
    assert rechercheVectorielle.rechercher_articles_similaires([0.1]) == [{"id": 1, "score": 0.9}]
    assert base.requetes[0][1] == ([0.1], None, None, [0.1], 10)
    assert base.fermetures == 1


def test_recherche_top_k(fausse_base):
    base = fausse_base(rechercheVectorielle)
    rechercheVectorielle.rechercher_articles_similaires([0.1], top_k=3)
    assert base.requetes[0][1][-1] == 3


def test_resumes_recents_parametres(fausse_base):
    base = fausse_base(resumesPrecedents)
    periode.definir_fin(FIN)
    assert resumesPrecedents.recuperer_resumes_recents() == []
    assert base.requetes[0][1] == (FIN, 3, FIN)
