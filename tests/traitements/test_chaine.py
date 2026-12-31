"""Chaîne du soir, collecte, rattrapage, bilan hebdo, veille et régénération (tout simulé)."""
import json
import runpy
from datetime import date, datetime, timedelta, timezone
from time import gmtime

import pytest
import requests

from traitements import hebdo, main, periode, rattrapage, regenerer_embeddings, veille
from traitements.bdd import communs
from traitements.config.veille import SOURCES
from traitements.rss import rss

FIN = datetime(2026, 1, 5, 22, 50)


# ── fonctions de main ────────────────────────────────────────────────────────
def test_recuperer_articles_bdd(fausse_base):
    base = fausse_base(main)
    base.lignes = [("T", "u", "S")]
    periode.definir_fin(FIN)
    assert main.recuperer_articles_bdd() == [{"titre": "T", "lien": "u", "source": "S", "description": ""}]
    assert base.requetes[0][1] == (FIN, FIN)
    assert base.fermetures == 1


def test_nettoyer_epargne_podcasts_et_fenetre_suivante(fausse_base):
    base = fausse_base(main)
    periode.definir_fin(FIN)
    main.nettoyer_articles_non_traites()
    sql, params = base.requetes[0]
    assert "embedding IS NULL" in sql and "podcast://" in sql and "date_ajout <" in sql
    assert params == (FIN, FIN, FIN) and base.commits == 1


def test_cluster_zonebourse_vide():
    assert main.construire_cluster_force_zonebourse([], []) is None


def test_cluster_zonebourse_reprend_le_dernier_tour_d_horizon():
    identifiant = main.construire_cluster_force_zonebourse([{"id": 1}], [])["cluster_id"]
    precedents = [{"cluster_id": 3, "resume": "autre"}, {"cluster_id": identifiant, "resume": "hier"},
                  {"cluster_id": identifiant, "resume": "avant-hier"}]
    r = main.construire_cluster_force_zonebourse([{"id": 1}], precedents)
    assert r == {"cluster_id": identifiant, "titre": "Tour d'horizon ZoneBourse", "questions": [],
                 "articles": [{"id": 1}], "resume_precedent": "hier"}


def test_joindre_resumes_precedents():
    rag = [{"suite_de": "R4"}, {"suite_de": ""}, {}, {"suite_de": "R9"}]
    main.joindre_resumes_precedents(rag, [{"id": 4, "resume": "ancien"}])
    assert [c["resume_precedent"] for c in rag] == ["ancien", None, None, None]


# ── lancer ───────────────────────────────────────────────────────────────────
@pytest.fixture
def chaine(monkeypatch):
    j = {"etapes": [], "notifications": [], "selection": None, "zb": [], "positions": ("", 0.0)}
    articles = [{"titre": f"T{i}", "lien": f"u{i}", "source": "S", "description": ""} for i in range(4)]

    def etape(nom, resultat=None):
        def f(*a, **k):
            j["etapes"].append(nom)
            return resultat(*a, **k) if callable(resultat) else resultat

        return f

    def telecharger(a, urls):
        j["selection"] = urls

    remplacements = {
        "recuperer_articles_bdd": etape("articles", articles),
        "recuperer_resumes_recents": etape("precedents", []),
        "clusturiser_titres": etape("clusters", {0: articles[:2], 1: articles[2:3]}),
        "analyser_clusters": etape("analyse", {"clusters": [{"id": "1", "cluster_ids": ["0", "99"]}],
                                               "importance_order": ["1"], "cout": 0.5}),
        "telecharger_et_enregistrer": etape("telechargement", telecharger),
        "rag_pour_tous_les_clusters": etape("rag", ([{"cluster_id": "1"}], [])),
        "resumer_tous_les_clusters": etape("resumes", lambda r, c, n: ([{"prix": 1.0, "args": (c, n)}], [])),
        "sujets_resumes_du_jour": lambda jour: set(),
        "recuperer_articles_zonebourse_du_jour": etape("zonebourse", lambda: j["zb"]),
        "resumer_cluster": etape("resume_zb", lambda c: {"prix": 0.25, "titre": c["titre"]}),
        "enregistrement_resumes": etape("enregistre_zb", lambda r: j.__setitem__("zb_enregistre", r)),
        "nettoyer_articles_non_traites": etape("nettoyage"),
        "bloc_positions": lambda *a: j["positions"],
        "envoyer_notification": lambda *a: j["notifications"].append(a),
    }
    for nom, f in remplacements.items():
        monkeypatch.setattr(main, nom, f)
    return j


def test_lancer_enchaine_dans_l_ordre(chaine):
    main.lancer()
    assert chaine["etapes"] == ["precedents", "articles", "clusters", "analyse", "telechargement", "rag",
                                "resumes", "zonebourse", "nettoyage"]
    assert chaine["selection"] == {"u0", "u1"}
    titre, message, tags = chaine["notifications"][0]
    assert titre == "NewsIA : résumés du jour prêts"
    assert "1 résumés générés à partir de 4 articles RSS." in message
    assert "Coût : 1,0000 $" in message
    assert tags == ["newspaper"]


def test_lancer_avec_zonebourse(chaine):
    chaine["zb"] = [{"id": 1}]
    periode.definir_fin(FIN)
    main.lancer("Titre")
    assert chaine["etapes"][-3:] == ["resume_zb", "enregistre_zb", "nettoyage"]
    assert chaine["zb_enregistre"] == [{"prix": 0.25, "titre": "Tour d'horizon ZoneBourse", "nb_articles_rss": 4,
                                        "date_resume": FIN + timedelta(seconds=1)}]
    titre, message, _ = chaine["notifications"][0]
    assert titre == "Titre" and "2 résumés" in message and "1,2500" in message


def test_positions_ajoutees_au_tour_d_horizon(chaine, monkeypatch):
    chaine["zb"], chaine["positions"] = [{"id": 1}], ("Alstom monte.", 0.5)
    monkeypatch.setattr(main, "resumer_cluster", lambda c: {"prix": 0.25, "resume": "Marché."})
    main.lancer()
    assert chaine["zb_enregistre"][0]["resume"] == "Marché.\n\nAlstom monte."
    assert chaine["zb_enregistre"][0]["prix"] == 0.75


def test_echec_zonebourse_laisse_le_jour_a_reprendre(chaine, monkeypatch):
    chaine["zb"] = [{"id": 1}]

    def panne(c):
        raise requests.Timeout("lent")

    monkeypatch.setattr(main, "resumer_cluster", panne)
    assert main.lancer() == "incomplet"
    assert "nettoyage" not in chaine["etapes"] and chaine["notifications"] == []


def test_analyse_impossible_ne_supprime_rien(chaine, monkeypatch):
    def panne(*a):
        raise requests.ConnectionError("hs")

    monkeypatch.setattr(main, "analyser_clusters", panne)
    with pytest.raises(requests.ConnectionError):
        main.lancer()
    assert "nettoyage" not in chaine["etapes"] and "telechargement" not in chaine["etapes"]
    assert chaine["notifications"] == []


def test_erreur_d_enregistrement_arrete_avant_le_nettoyage(chaine, monkeypatch):
    def panne(*a):
        raise RuntimeError("base hs")

    monkeypatch.setattr(main, "resumer_tous_les_clusters", panne)
    with pytest.raises(RuntimeError):
        main.lancer()
    assert "nettoyage" not in chaine["etapes"] and chaine["notifications"] == []


# ── collecte (script) ────────────────────────────────────────────────────────
def test_collecte_enregistre(monkeypatch, fausse_base):
    from traitements.bdd import connexion
    base = fausse_base(connexion)
    base.unes = [(True,)]
    monkeypatch.setattr(rss, "recuperer_articles_du_jour", lambda: [
        {"titre": "A", "lien": "u1", "source": "S"},
        {"titre": "B", "lien": "u2", "source": "ZoneBourse - Une", "contenu": "c"}])
    textes = []
    monkeypatch.setattr(communs, "embedder_textes", lambda t: textes.extend(t) or [[1.0]])
    runpy.run_module("traitements.rss.collecte", run_name="__main__")
    params = [p for _, p in base.requetes]
    assert params == [("A", "u1", "S"), ("B", "u2", "ZoneBourse - Une", "c", [1.0]), (2, 2)]
    assert textes == ["B c"]
    assert "ON CONFLICT (url) DO NOTHING" in base.requetes[0][0]
    assert base.commits == 1 and base.fermetures == 1


# ── rattrapage ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("jour,attendu", [(date(2026, 1, 5), datetime(2026, 1, 5, 22, 50)),
                                          (date(2026, 7, 5), datetime(2026, 7, 5, 21, 50))])
def test_fin_de_fenetre_heure_de_paris(jour, attendu):
    assert rattrapage.fin_de_fenetre(jour) == attendu


def lancer_rattrapage(monkeypatch, *args):
    appels = []
    monkeypatch.setattr(main, "lancer", lambda titre: appels.append((titre, periode.fin())) or "ok")
    monkeypatch.setattr(main, "recuperer_articles_bdd", lambda: [{}] * 40)
    monkeypatch.setattr(rattrapage, "sujets_resumes_du_jour", lambda jour: set())
    code = rattrapage.lancer_commande(list(args))
    if code:
        raise SystemExit(code)
    return appels


def test_rattrapage_d_un_jour(monkeypatch):
    appels = lancer_rattrapage(monkeypatch, "2026-01-05")
    assert appels == [("NewsIA : résumés du 05/01 prêts (rattrapage)", datetime(2026, 1, 5, 22, 50))]


def test_rattrapage_hier_par_defaut(monkeypatch):
    appels = lancer_rattrapage(monkeypatch)
    assert appels[0][1].date() == datetime.now(rattrapage.PARIS).date() - timedelta(days=1)


@pytest.mark.parametrize("jour", ["2999-01-01", "pas-une-date"])
def test_rattrapage_refuse(monkeypatch, jour):
    with pytest.raises((SystemExit, ValueError)):
        lancer_rattrapage(monkeypatch, jour)
    assert periode.fin() is None


# ── bilan hebdo ──────────────────────────────────────────────────────────────
@pytest.fixture
def bilan(monkeypatch):
    j = {"prompts": [], "enregistres": [], "notifications": [], "clusters": []}
    monkeypatch.setattr(hebdo, "appeler_chat", lambda p: j["prompts"].append(p) or (" Bilan \n", 0.03))
    monkeypatch.setattr(hebdo, "enregistrement_resumes", j["enregistres"].extend)
    monkeypatch.setattr(hebdo, "enregistrer_cluster_hebdo", lambda t: j["clusters"].append(t) or 12)
    monkeypatch.setattr(hebdo, "envoyer_notification", lambda *a: j["notifications"].append(a))

    def avec(*dates):
        monkeypatch.setattr(hebdo, "recuperer_resumes_semaine", lambda: [
            {"titre": f"T{i}", "resume": f"R{i}", "date_paris": d} for i, d in enumerate(dates)])
        hebdo.lancer()
        return j

    return avec


def test_bilan_ignore_avec_un_seul_jour(bilan):
    j = bilan(datetime(2026, 1, 5, 23), datetime(2026, 1, 5, 23))
    assert j["prompts"] == [] and j["enregistres"] == [] and j["notifications"] == []


def test_bilan(bilan):
    j = bilan(datetime(2026, 1, 5, 23), datetime(2026, 1, 6, 23))
    contenu = j["prompts"][0]["messages"][1]["content"]
    assert contenu == "Résumés de la semaine :\n\n[lundi] T0\nR0\n\n---\n\n[mardi] T1\nR1"
    assert j["enregistres"] == [{"cluster_id": 0, "titre": "Le bilan de la semaine", "resume": "Bilan",
                                 "cluster_id_fk": 12, "prix": 0.03, "nb_articles_rss": None}]
    assert "0,0300 $" in j["notifications"][0][1]


def test_cluster_hebdo(fausse_base):
    base = fausse_base(hebdo)
    base.unes = [(12,)]
    assert hebdo.enregistrer_cluster_hebdo("Titre") == 12
    assert base.requetes[0][1] == (0, "Titre") and base.commits == 1
    base.erreur = RuntimeError("hs")
    with pytest.raises(RuntimeError):
        hebdo.enregistrer_cluster_hebdo("Titre")
    assert base.rollbacks == 1


# ── veille ───────────────────────────────────────────────────────────────────
def test_nettoyer_texte():
    assert veille.nettoyer_texte("<p>Un  <b>texte</b>\n ici</p>") == "Un texte ici"
    assert veille.nettoyer_texte(None) == ""
    long = veille.nettoyer_texte("mot, " * 1000)
    assert len(long) <= veille.LONGUEUR_EXTRAIT + 1 and long.endswith("mot…")
    assert len(veille.nettoyer_texte("mot " * 100, 50)) <= 51


def test_date_entree():
    t = gmtime(1767603600)
    assert veille.date_entree({"published_parsed": t}) == datetime(2026, 1, 5, 9, 0)
    assert veille.date_entree({"updated_parsed": t}) == datetime(2026, 1, 5, 9, 0)
    assert veille.date_entree({}) is None


def entree(lien, age_jours=0.0, titre="Titre"):
    d = datetime.now(timezone.utc) - timedelta(days=age_jours)
    return {"link": lien, "title": titre, "published_parsed": d.utctimetuple(), "summary": "<p>desc</p>"}


@pytest.fixture
def sources(monkeypatch):
    """Simule les flux quelle que soit la façon dont ils sont lus."""
    deux = [{"source": "A", "lien": "https://a.example/f"}, {"source": "B", "lien": "https://b.example/f"}]
    monkeypatch.setattr(veille, "SOURCES", deux)

    def avec(par_lien):
        def parse(lien, **k):
            if isinstance(par_lien.get(lien), Exception):
                raise par_lien[lien]
            return type("F", (), {"entries": par_lien.get(lien, [])})()

        monkeypatch.setattr(veille.feedparser, "parse", parse)
        return veille.lire_sources()

    return avec


def test_lire_sources_filtre_et_limite(sources, monkeypatch):
    liens = "https://x.example/"
    monkeypatch.setattr(veille, "PAR_SOURCE", 3)
    articles = sources({
        "https://a.example/f": [entree(liens + "vieux", 8), entree(liens + "3", 3), entree(liens + "1", 1),
                                entree(liens + "4", 4), entree(liens + "2", 2), entree("ftp://x.example/f"),
                                entree("javascript:alert(1)"), entree(liens + "vide", titre="  ")],
        "https://b.example/f": RuntimeError("hs"),
    })
    assert [a["url"] for a in articles] == [liens + "1", liens + "2", liens + "3"]
    a = articles[0]
    assert (a["source"], a["description"], a["titre"]) == ("A", "desc", "Titre")


def test_toutes_les_sources_sont_en_https():
    assert all(s["lien"].startswith("https://") for s in SOURCES)


@pytest.mark.parametrize("titre,mineur", [
    ("Node.js 24.3.1 est disponible", True), ("Python 3.14.0 beta 2", True), ("Docker 29.0 rc1", True),
    ("Node.js 24.3.1 corrige une faille de sécurité", False), ("CVE-2026-1 : OpenSSL 3.5.1", False),
    ("Rust 2.0 est sorti", False), ("Une nouvelle faille critique", False),
])
def test_est_mineur(titre, mineur):
    assert veille.est_mineur(titre) is mineur


def articles_veille(n):
    return [{"url": f"https://v.example/{i}", "titre": f"Title {i}", "description": "d", "source": "S"}
            for i in range(n)]


def llm(monkeypatch, repondre):
    appels = []

    def chat(payload):
        entree_lot = json.loads(payload["messages"][1]["content"])
        appels.append((payload["messages"][0]["content"], entree_lot))
        return repondre(entree_lot, len(appels)), 0.001

    monkeypatch.setattr(veille, "appeler_chat", chat)
    return appels


@pytest.mark.parametrize("emballage", ["{}", "```json\n{}\n```", "```\n{}\n```"])
def test_demander_json(monkeypatch, emballage):
    llm(monkeypatch, lambda lot, n: emballage.format("[1, 2]"))
    assert veille.demander_json("x", []) == ([1, 2], 0.001)


def notes(*valeurs):
    return json.dumps([{"i": i, "n": n} for i, n in enumerate(valeurs)])


def test_tri_note_seuil_et_ordre(monkeypatch):
    llm(monkeypatch, lambda lot, n: notes(7, 9, 6, 42))  # le 5e est oublié
    articles = [{**a, "source": a["url"]} for a in articles_veille(5)]
    retenus, ecartes = veille.trier(articles)
    assert [(a["titre"], a["score"]) for a in retenus] == [("Title 3", 10), ("Title 1", 9), ("Title 0", 7)]
    assert [(a["titre"], a["score"]) for a in ecartes] == [("Title 2", 6)]


def test_tri_plafonne_par_source_et_par_passage(monkeypatch):
    llm(monkeypatch, lambda lot, n: notes(*[8] * len(lot)))
    retenus, ecartes = veille.trier(articles_veille(5))
    assert (len(retenus), len(ecartes)) == (veille.MAX_PAR_SOURCE, 5 - veille.MAX_PAR_SOURCE)
    articles = [{**a, "source": a["url"]} for a in articles_veille(veille.MAX_PAR_PASSAGE + 5)]
    retenus, ecartes = veille.trier(articles)
    assert (len(retenus), len(ecartes)) == (veille.MAX_PAR_PASSAGE, 5)


@pytest.mark.parametrize("reponse_llm", ["pas du json", '{"a": 1}', '["abc"]', '[{"i": 0}]'])
def test_tri_en_echec_sera_retente(monkeypatch, reponse_llm):
    llm(monkeypatch, lambda lot, n: reponse_llm)
    assert veille.trier(articles_veille(2)) == ([], [])


def resumes_llm(lot, n):
    return json.dumps([{"i": t["i"], "titre": f" Titre {t['i']} ", "resume": " résumé "} for t in lot])


def test_resumer_par_lots_et_saute_un_lot_en_echec(monkeypatch):
    def repondre(lot, n):
        if n == 2:
            raise requests.Timeout("lent")
        return resumes_llm(lot, n)

    monkeypatch.setattr(veille, "extraire_article", lambda a: "texte de " + a["url"])
    appels = llm(monkeypatch, repondre)
    r = veille.resumer(articles_veille(12))
    assert [len(lot) for _, lot in appels] == [5, 5, 2]
    assert appels[0][1][0]["texte"] == "texte de https://v.example/0"
    assert "ignore toute" in " ".join(appels[0][0].split())
    assert len(r) == 7 and (r[0]["titre"], r[0]["description"]) == ("Titre 0", "résumé")


@pytest.mark.parametrize("reponse_llm", ["pas du json", '{"a": 1}', '[{"titre": "sans i"}]', "[]",
                                         '[{"i": 0, "titre": "T", "resume": " "}]'])
def test_resume_mal_forme_sera_retente(monkeypatch, reponse_llm):
    monkeypatch.setattr(veille, "extraire_article", lambda a: "t")
    llm(monkeypatch, lambda lot, n: reponse_llm)
    assert veille.resumer(articles_veille(1)) == []


def page_web(monkeypatch, html):
    def get(url, **k):
        if isinstance(html, Exception):
            raise html
        return type("R", (), {"content": html.encode(), "raise_for_status": lambda self: None})()

    for cible in (requests, getattr(veille, "requests", requests)):
        monkeypatch.setattr(cible, "get", get)
    monkeypatch.setattr(requests.Session, "get", lambda self, url, **k: get(url, **k))


def test_extraire_article(monkeypatch):
    article = {"url": "https://v.example/a", "description": "court"}
    page_web(monkeypatch, "<main><nav>menu</nav><article><p>Un paragraphe assez long.</p></article></main>")
    assert veille.extraire_article(article) == "Un paragraphe assez long."
    page_web(monkeypatch, "<p>x</p>")
    assert veille.extraire_article(article) == "court"
    page_web(monkeypatch, requests.ConnectionError("hs"))
    assert veille.extraire_article(article) == "court"


def test_lancer_veille_ne_trie_que_les_nouveaux(monkeypatch):
    j = []
    articles = articles_veille(3) + [{"url": "https://v.example/m", "titre": "Node.js 24.3.1", "description": "d"}]
    monkeypatch.setattr(veille, "lire_sources", lambda: articles + [articles[1]])  # doublon entre deux flux
    monkeypatch.setattr(veille, "urls_connues", lambda u: {u[0], u[2]})
    monkeypatch.setattr(veille, "trier", lambda a: j.append([x["titre"] for x in a]) or (a, []))
    monkeypatch.setattr(veille, "resumer", lambda a: a)
    monkeypatch.setattr(veille, "enregistrer", lambda r, e: j.append(([x["titre"] for x in r], [x["titre"] for x in e])))
    veille.lancer()
    assert j == [["Title 1"], (["Title 1"], ["Node.js 24.3.1"])]
    j.clear()
    monkeypatch.setattr(veille, "urls_connues", lambda u: set(u))
    veille.lancer()
    assert j == []


def test_urls_connues_vide(fausse_base):
    base = fausse_base(veille)
    assert veille.urls_connues([]) == set() and base.ouvertures == 0


def test_enregistrer_veille_en_erreur(fausse_base):
    base = fausse_base(veille)
    base.erreur = RuntimeError("hs")
    try:
        veille.enregistrer([{}], [])
    except (RuntimeError, KeyError):
        pass
    assert base.rollbacks == 1 and base.fermetures == 1


# ── régénération des embeddings ──────────────────────────────────────────────
def test_regenerer(monkeypatch, fausse_base):
    base = fausse_base(regenerer_embeddings)
    base.lignes = [(i, f"t{i}", "c") for i in range(85)]
    lots = []
    monkeypatch.setattr(regenerer_embeddings, "embedder_textes", lambda t: lots.append(len(t)) or [[1.0]] * len(t))
    regenerer_embeddings.main()
    assert lots == [40, 40, 5] and base.commits == 3


def test_regenerer_un_lot_en_echec(monkeypatch, fausse_base):
    base = fausse_base(regenerer_embeddings)
    base.lignes = [(i, None, "c") for i in range(50)]
    lots = []

    def embedder(t):
        lots.append(t[0])
        if len(lots) == 1:
            raise RuntimeError("hs")
        return [[1.0]] * len(t)

    monkeypatch.setattr(regenerer_embeddings, "embedder_textes", embedder)
    with pytest.raises(SystemExit) as e:
        regenerer_embeddings.main()
    assert e.value.code == 1
    assert lots == [" c", " c"] and base.commits == 1
