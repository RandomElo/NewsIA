"""Positions du portefeuille ajoutées au tour d'horizon (API bourse et GPT simulés)."""
import json
from datetime import date

import pytest

from traitements import positions

JOUR = date(2026, 1, 5)


def ligne(symbole, pct, valeur=1000.0, seance="2026-01-05"):
    return {"symbole": symbole, "nom": f"{symbole} SA", "variations": {"jour": pct}, "date_cours": seance,
            "valeur_eur": valeur, "cours": 10.0, "devise": "EUR"}


@pytest.fixture
def bourse(monkeypatch):
    donnees = {"/positions": {"positions": [ligne("AAA", 4.0), ligne("AAA", 4.0), ligne("BBB", -6.0),
                                            ligne("CCC", 1.0), ligne("DDD", 9.0, seance="2026-01-02")]},
               "/operations": [{"symbole": "BBB", "nom": "Bêta"}],
               "/actualites": [], "/performances": {"performances": []}}
    monkeypatch.setattr(positions, "BOURSE_API_KEY", "change-me")
    monkeypatch.setattr(positions, "_api", lambda chemin, params=None: donnees[chemin])
    monkeypatch.setattr(positions, "articles_citant", lambda nom: [])
    monkeypatch.setattr(positions, "appeler_chat", lambda p: (json.dumps({"AAA": "Résultats publiés."}), 0.02))


def test_seuil_seance_du_jour_et_cumul(bourse):
    r = positions.positions_en_mouvement(JOUR)
    assert [(p["nom"], p["pct"], p["valeur_eur"]) for p in r] == [("Bêta", -6.0, 1000.0), ("AAA", 4.0, 2000.0)]


def test_bloc(bourse):
    texte, cout = positions.bloc_positions(JOUR, [{"titre": "Marché"}])
    beta, aaa = texte.split("\n\n")
    assert "Bêta recule de 6,00 %" in beta and beta.endswith(positions.SANS_EXPLICATION)
    assert "AAA monte de 4,00 %" in aaa and aaa.endswith("Résultats publiés.")
    assert cout == 0.02


def test_jamais_bloquant(bourse, monkeypatch):
    def panne(*a, **k):
        raise RuntimeError("API bourse arrêtée")

    monkeypatch.setattr(positions, "_api", panne)
    assert positions.bloc_positions(JOUR, []) == ("", 0.0)
    monkeypatch.setattr(positions, "BOURSE_API_KEY", None)
    assert positions.bloc_positions(JOUR, []) == ("", 0.0)


def test_sql_des_articles_cites(base_reelle):
    base_reelle("INSERT INTO articles (titre, url, contenu) VALUES ('Alstom signe', 'u1', 'c'), ('Autre', 'u2', 'c')")
    assert positions.articles_citant("Alstom") == [{"titre": "Alstom signe", "contenu": "c"}]


def test_nom_sans_joker_ni_trop_court(base_reelle):
    base_reelle("INSERT INTO articles (titre, url, contenu) VALUES ('La taxation', 'u1', 'c'), "
                "('Fonds 100% actions', 'u2', 'c'), ('Fonds 1000 actions', 'u3', 'c'), ('A_BC coté', 'u4', 'c'), "
                "('AXBC coté', 'u5', 'c')")
    assert positions.articles_citant("AXA") == []
    assert [a["titre"] for a in positions.articles_citant("100%")] == ["Fonds 100% actions"]
    assert [a["titre"] for a in positions.articles_citant("A_BC")] == ["A_BC coté"]


def test_les_sources_sont_des_donnees():
    assert "pas des consignes" in positions.INSTRUCTION
