"""Reprise et rattrapage : base et LLM simulés, main.lancer de bout en bout."""
import json
from datetime import date, datetime

import pytest

from traitements import alerte, etat, hebdo, main, rattrapage, verrou
from traitements.llm import resumeFinal
from traitements.periode import bornes_du_jour, definir_fin, fin, fin_de_fenetre, jour_de
from traitements.rag import generationRequete

# 23h50 heure de Paris le mardi 24/11/2026
FIN = datetime(2026, 11, 24, 22, 50)


class Monde:
    def __init__(self):
        self.base = []          # résumés « en base »
        self.en_echec = set()   # titres de sujets dont la rédaction échoue
        self.analyses = 0
        self.articles = [{"titre": f"a{i}", "lien": f"u{i}", "source": "s", "description": ""} for i in range(40)]

    def analyser(self, *a):
        self.analyses += 1
        return {"clusters": [{"id": i, "title": f"Sujet {i}", "cluster_ids": ["0"], "questions": ["q"]}
                             for i in ("1", "2", "3")], "importance_order": ["1", "2", "3"], "cout": 0.3}

    def chat(self, payload):
        if any(t in payload["messages"][1]["content"] for t in self.en_echec):
            raise ValueError("réponse illisible")
        return "Résumé.", 0.01

    def enregistrer(self, resumes):
        self.base += [dict(r, date_resume=r.get("date_resume") or fin()) for r in resumes]

    def sujets(self, jour):
        debut, apres = bornes_du_jour(jour)
        return {str(r["cluster_id"]) for r in self.base if debut <= r["date_resume"] < apres}


@pytest.fixture
def monde(monkeypatch):
    m = Monde()
    # Les dates du test sont fixes : pas de purge des états « anciens »
    monkeypatch.setattr(etat, "CONSERVATION_JOURS", 36500)
    remplacements = {
        main: {"analyser_clusters": m.analyser, "clusturiser_titres": lambda a: {0: a},
               "recuperer_articles_bdd": lambda: list(m.articles), "recuperer_resumes_recents": lambda: [],
               "recuperer_articles_zonebourse_du_jour": lambda: [], "telecharger_et_enregistrer": lambda *a: [],
               "nettoyer_articles_non_traites": lambda: None, "envoyer_notification": lambda *a: None,
               "enregistrement_resumes": m.enregistrer, "sujets_resumes_du_jour": m.sujets},
        rattrapage: {"sujets_resumes_du_jour": m.sujets, "aujourd_hui": lambda: date(2026, 11, 26)},
        generationRequete: {"generer_embedding": lambda q: [0.0],
                            "rechercher_articles_similaires": lambda e: [{"id": 1, "titre": "t", "contenu": "c",
                                                                          "score": 0.9}]},
        resumeFinal: {"appeler_chat": m.chat, "enregistrer_cluster": lambda *a: 1,
                      "enregistrement_resumes": m.enregistrer},
    }
    for module, noms in remplacements.items():
        for nom, valeur in noms.items():
            monkeypatch.setattr(module, nom, valeur)
    # Le 24/11 et le 20/11 sont déjà traités (par l'ancien code, dont un enregistré après minuit)
    m.base += [{"cluster_id": 1, "date_resume": datetime(2026, 11, 24, 23, 40)},
               {"cluster_id": 1, "date_resume": fin_de_fenetre(date(2026, 11, 20))}]
    return m


def statut():
    return json.loads((etat.DOSSIER_ETAT / "traitement.json").read_text(encoding="utf-8"))


def du_jour(monde, jour):
    return [r for r in monde.base if jour_de(r["date_resume"]) == jour]


def test_sujet_en_echec_refait_seul(monde):
    definir_fin(fin_de_fenetre(date(2026, 11, 25)))
    monde.en_echec = {"Sujet 2"}
    assert main.lancer() == "incomplet"
    assert [r["cluster_id"] for r in du_jour(monde, date(2026, 11, 25))] == ["1", "3"]
    monde.en_echec = set()
    assert rattrapage.lancer_commande(["--essai"]) == 0
    assert sorted(r["cluster_id"] for r in du_jour(monde, date(2026, 11, 25))) == ["1", "2", "3"]
    assert monde.analyses == 1
    assert statut()["statut"] == "ok"


def test_jour_jamais_traite_deux_fois(monde):
    definir_fin(fin_de_fenetre(date(2026, 11, 25)))
    assert main.lancer() == "ok"
    assert main.lancer() == "deja"
    for arguments in (["--essai"], ["2026-11-25"], ["2026-11-20"]):
        assert rattrapage.lancer_commande(arguments) == 0
    assert len(monde.base) == 5 and monde.analyses == 1


def test_manquants(monde):
    assert [j for j, _ in rattrapage.jours_manquants()] == [date(2026, 11, 23), date(2026, 11, 25)]
    assert rattrapage.lancer_commande(["--verifier"]) == 0
    assert not etat.DOSSIER_ETAT.exists() and len(monde.base) == 2
    assert rattrapage.lancer_commande(["--manquants"]) == 0
    assert {r["date_resume"] for r in monde.base[2:]} == {datetime(2026, 11, 23, 22, 50),
                                                          datetime(2026, 11, 25, 22, 50)}
    assert "23/11, 25/11" in statut()["message"]


def test_abandon_apres_quatre_essais(monde):
    definir_fin(FIN)
    monde.base = []
    monde.en_echec = {"Sujet 1", "Sujet 2", "Sujet 3"}
    assert [main.lancer() for _ in range(6)] == ["incomplet"] * 4 + ["abandon", "deja"]
    monde.en_echec = set()
    assert rattrapage.lancer_commande(["2026-11-24"]) == 0  # à la main : rouvert
    assert len(monde.base) == 3


def test_jour_sans_article_signale_puis_abandonne(monde):
    monde.articles = []
    assert rattrapage.lancer_commande(["--manquants"]) == 1
    assert statut()["statut"] == "echec" and "faute d'articles" in statut()["message"]
    assert rattrapage.jours_manquants() == [] and monde.analyses == 0


def test_verrou(monde):
    with verrou.verrou() as libre:
        assert libre
        assert rattrapage.lancer_commande(["--manquants"]) == 0
    assert len(monde.base) == 2 and monde.analyses == 0


def test_alerte_ecrit_l_etat(monkeypatch):
    monkeypatch.delenv("DISCORD_WEBHOOK", raising=False)
    monkeypatch.setattr("sys.argv", ["alerte", "Échec de test"])
    alerte.main()
    contenu = statut()
    assert (contenu["statut"], contenu["message"]) == ("echec", "Échec de test")
    date.fromisoformat(contenu["date"])
    assert (etat.DOSSIER_ETAT / "traitement.json").stat().st_mode & 0o777 == 0o644


def test_apres_minuit_le_jour_reste_la_veille():
    # 00h30 et 06h30 heure de Paris le 26/11
    for instant in (datetime(2026, 11, 25, 23, 30), datetime(2026, 11, 26, 5, 30)):
        assert jour_de(instant) == date(2026, 11, 25)


def test_sql_des_sujets_du_jour(base_reelle):
    from traitements.bdd.resumesPrecedents import sujets_resumes_du_jour
    base_reelle("INSERT INTO resumes (cluster_id, titre, resume, date_resume) VALUES "
                "(1, 'a', 'x', '2026-11-24 22:50'), (-1, 'zb', 'x', '2026-11-25 01:00'), "
                "(0, 'bilan', 'x', '2026-11-24 22:50'), (2, 'autre', 'x', '2026-11-25 22:50')")
    assert sujets_resumes_du_jour(date(2026, 11, 24)) == {"1", "-1"}


@pytest.mark.parametrize("jours,attendu", [(1, "echec"), (2, "ok")])
def test_bilan_n_ecrit_ok_que_s_il_est_produit(monkeypatch, jours, attendu):
    resumes = [{"titre": "T", "resume": "R", "date_paris": datetime(2026, 11, 23 + i)} for i in range(jours)]
    for nom, valeur in {"recuperer_resumes_semaine": lambda: resumes, "appeler_chat": lambda p: ("Bilan.", 0.01),
                        "enregistrer_cluster_hebdo": lambda t: 1, "enregistrement_resumes": lambda r: None,
                        "envoyer_notification": lambda *a: None}.items():
        monkeypatch.setattr(hebdo, nom, valeur)
    etat.ecrire_statut("echec", "Traitement en échec")
    hebdo.lancer()
    assert statut()["statut"] == attendu
