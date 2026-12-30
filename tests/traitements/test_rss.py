"""Flux RSS, filtres, cascade de téléchargement et ZoneBourse, sans réseau ni navigateur."""
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace

import feedparser
import pytest
import requests

from traitements.rss import rss

_PARSE = feedparser.parse
MAINTENANT = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc)
LONG = ("Le gouvernement a présenté ce matin un plan détaillé pour moderniser les réseaux électriques. "
        "Les opérateurs saluent une avancée attendue depuis plusieurs années. ") * 4


def page(texte=LONG, entete=""):
    paragraphes = "".join(f"<p>{p}.</p>" for p in texte.split(". ") if p)
    return f"<html lang=\"fr\"><head><title>T</title>{entete}</head><body><article>{paragraphes}</article></body></html>"


class Fige(datetime):
    @classmethod
    def now(cls, tz=None):
        return MAINTENANT.astimezone(tz) if tz else MAINTENANT.replace(tzinfo=None)


@pytest.fixture(autouse=True)
def stats_neuves(monkeypatch):
    rss._stats_domaines.clear()

    def interdit(*a, **k):
        raise AssertionError("navigateur ou réseau non simulé")

    monkeypatch.setattr(rss._SESSION, "get", interdit)
    monkeypatch.setattr(rss, "sync_playwright", interdit)
    yield
    rss._stats_domaines.clear()


def reponse(texte="", statut=200):
    def raise_for_status():
        if statut >= 400:
            raise requests.HTTPError(str(statut))

    return SimpleNamespace(status_code=statut, text=texte, content=texte.encode(), raise_for_status=raise_for_status)


# ── lecture des flux ─────────────────────────────────────────────────────────
def flux_xml(*entrees):
    items = "".join(
        "<item><title>{t}</title>{l}{d}<description>{desc}</description></item>".format(
            t=e.get("titre", "T"),
            l=f"<link>{e['lien']}</link>" if e.get("lien") else "",
            d=f"<pubDate>{format_datetime(e['date'])}</pubDate>" if e.get("date") else "",
            desc=e.get("desc", "d"),
        )
        for e in entrees
    )
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>c</title>{items}</channel></rss>'


@pytest.fixture
def flux(monkeypatch):
    """Sert des flux RSS réels (XML) quelle que soit la façon de les lire (parse(url) ou GET puis parse)."""
    contenus = {}

    def parse(source, *a, **k):
        if isinstance(source, str) and source.startswith("http"):
            if source not in contenus:
                raise OSError("injoignable")
            return _PARSE(contenus[source])
        return _PARSE(source, *a, **k)

    def get(url, *a, **k):
        if url not in contenus:
            raise OSError("injoignable")
        return reponse(contenus[url])

    monkeypatch.setattr(rss.feedparser, "parse", parse)
    monkeypatch.setattr(rss._SESSION, "get", get)
    monkeypatch.setattr(rss, "datetime", Fige)
    monkeypatch.setattr(rss, "MODE", "production")
    return contenus


def lire(*elements):
    return rss._recuperer_titres_flux(list(elements))


F = {"lien": "http://flux.example/rss", "source": "Flux"}


def test_fenetre_de_production(flux):
    debut = datetime(2026, 1, 14, 6, 1, tzinfo=timezone.utc)
    flux[F["lien"]] = flux_xml(
        {"titre": "limite", "lien": "https://a.example/1", "date": debut},
        {"titre": "trop vieux", "lien": "https://a.example/2", "date": debut - timedelta(minutes=2)},
        {"titre": "récent", "lien": "https://a.example/3", "date": MAINTENANT - timedelta(minutes=1)},
        {"titre": "futur lointain", "lien": "https://a.example/4", "date": MAINTENANT + timedelta(days=1)},
    )
    assert [a["titre"] for a in lire(F)] == ["limite", "récent"]


def test_structure_des_articles(flux):
    date = MAINTENANT - timedelta(hours=1)
    flux[F["lien"]] = flux_xml({"titre": "T", "lien": "https://a.example/1", "date": date, "desc": "Résumé"})
    assert lire(F) == [{"titre": "T", "lien": "https://a.example/1", "source": "Flux", "description": "Résumé",
                        "date_pub": format_datetime(date)}]


def test_sans_lien_ou_sans_date_ignore(flux):
    flux[F["lien"]] = flux_xml({"date": MAINTENANT - timedelta(hours=1)}, {"lien": "https://a.example/2"})
    assert lire(F) == []


def test_source_deduite_de_l_hote(flux):
    flux[F["lien"]] = flux_xml({"lien": "https://a.example/1", "date": MAINTENANT - timedelta(hours=1)})
    assert lire({"lien": F["lien"]})[0]["source"] == "flux.example"


def test_flux_en_erreur_n_arrete_pas_les_autres(flux):
    flux[F["lien"]] = flux_xml({"lien": "https://a.example/1", "date": MAINTENANT - timedelta(hours=1)})
    assert len(lire({"lien": "http://panne.example/rss"}, F)) == 1


def test_mode_dev_ne_garde_que_la_veille(flux, monkeypatch):
    monkeypatch.setattr(rss, "MODE", "dev")
    flux[F["lien"]] = flux_xml({"titre": "hier", "lien": "https://a.example/1", "date": MAINTENANT - timedelta(days=1)},
                               {"titre": "jour", "lien": "https://a.example/2", "date": MAINTENANT})
    assert [a["titre"] for a in lire(F)] == ["hier"]


@pytest.mark.parametrize("lien", ["file:///etc/passwd", "http://127.0.0.1:5432/", "http://192.168.0.1/",
                                  "http://[::1]/", "http://169.254.169.254/", "http://100.64.0.8/", "http://news.home/"])
def test_liens_dangereux_ecartes(flux, lien):
    flux[F["lien"]] = flux_xml({"lien": lien, "date": MAINTENANT - timedelta(hours=1)})
    assert lire(F) == []


@pytest.mark.parametrize("chaine,attendu", [
    ("2026-01-05T10:00:00+00:00", datetime(2026, 1, 5, 10, tzinfo=timezone.utc)),
    ("Mon, 05 Jan 2026 10:00:00 GMT", datetime(2026, 1, 5, 10, tzinfo=timezone.utc)),
    ("n'importe quoi", None), ("", None),
])
def test_analyser_date(chaine, attendu):
    assert rss.analyser_date(chaine) == attendu


def test_recuperer_articles_du_jour(monkeypatch):
    monkeypatch.setattr(rss, "ALL_FLUX", [["a"], ["b"], ["panne"]])

    def titres(elements):
        if elements == ["panne"]:
            raise RuntimeError("hs")
        return [{"titre": elements[0]}]

    monkeypatch.setattr(rss, "_recuperer_titres_flux", titres)
    monkeypatch.setattr(rss, "_recuperer_article_principal_zonebourse", lambda: {"titre": "zb"})
    assert sorted(a["titre"] for a in rss.recuperer_articles_du_jour()) == ["a", "b", "zb"]
    monkeypatch.setattr(rss, "_recuperer_article_principal_zonebourse", lambda: None)
    assert sorted(a["titre"] for a in rss.recuperer_articles_du_jour()) == ["a", "b"]


# ── filtres de contenu ───────────────────────────────────────────────────────
@pytest.mark.parametrize("signal", ["cf-browser-verification", "Access Denied", "please verify you are a HUMAN",
                                    "captcha", "Enable JavaScript", "DDoS protection"])
def test_page_bloquee(signal):
    assert rss._page_bloquee(f"<html>{signal}</html>")


def test_page_normale():
    assert not rss._page_bloquee(page())


def test_contenu_parasite():
    assert rss._contenu_parasite("Accept all cookies pour continuer")
    assert not rss._contenu_parasite("Accept all cookies " + "x" * 900)
    assert not rss._contenu_parasite("Un article normal")


@pytest.mark.parametrize("url", ["https://www.theverge.com/x", "https://exemple.org/x"])
def test_attente_domcontentloaded_partout(url):
    nav = FauxNavigateur()
    rss._charger_page(nav, url, 1000)
    assert nav.goto[1]["wait_until"] == "domcontentloaded"


def test_nettoyer_resume_rss():
    brut = "<p>Voici &amp; là " + "mot " * 30 + "</p>"
    texte = rss._nettoyer_resume_rss(brut)
    assert texte.startswith("Voici & là") and "<" not in texte and "  " not in texte
    assert rss._nettoyer_resume_rss("trop court") is None
    assert rss._nettoyer_resume_rss("") is None


def test_extraire_texte():
    texte = rss._extraire_texte("https://exemple.org/a", page())
    assert "réseaux électriques" in texte


def test_extraire_texte_trop_court():
    assert rss._extraire_texte("https://exemple.org/a", "<html><body><p>Court.</p></body></html>") is None


def test_extraire_texte_selecteurs_de_secours():
    corps = "mot " * 80
    html = f"<html><body><div class='detailMain'>{corps}</div></body></html>"
    assert rss._extraire_texte("https://www.cbc.ca/a", html).startswith("mot mot")


# ── téléchargement ───────────────────────────────────────────────────────────
def test_telecharger_html_et_cache(monkeypatch):
    appels = []
    monkeypatch.setattr(rss._SESSION, "get", lambda u, **k: appels.append((u, k)) or reponse(page()))
    cache = {}
    assert rss.telecharger_html("https://exemple.org/a", cache) == page()
    assert rss.telecharger_html("https://exemple.org/a", cache) == page()
    assert [(u, k["timeout"]) for u, k in appels] == [("https://exemple.org/a", 15)]


def test_domaine_bloque_par_ip():
    with pytest.raises(ValueError, match="Domaine bloqué par IP"):
        rss.telecharger_html("https://www.zonebourse.com/a")


@pytest.mark.parametrize("statut", [401, 402, 403])
def test_paywall(monkeypatch, statut):
    monkeypatch.setattr(rss._SESSION, "get", lambda u, **k: reponse("", statut))
    with pytest.raises(rss.ErreurPaywall):
        rss.telecharger_html("https://exemple.org/a")


@pytest.mark.parametrize("cas", [reponse("", 500), reponse("<html>captcha</html>")])
def test_repli_sur_playwright(monkeypatch, cas):
    monkeypatch.setattr(rss._SESSION, "get", lambda u, **k: cas)
    monkeypatch.setattr(rss, "telecharger_avec_playwright", lambda u: "<html>rendu</html>")
    assert rss.telecharger_html("https://exemple.org/a") == "<html>rendu</html>"


class FauxNavigateur:
    def __init__(self, statut=200, html="<html>ok</html>"):
        self.statut, self.html = statut, html
        self.fermetures, self.routes, self.attentes = [], [], []

    def new_context(self, **k):
        self.options = k
        nav = self

        class Page:
            def add_init_script(self, s):
                pass

            def goto(self, url, **k):
                nav.goto = (url, k)
                return SimpleNamespace(status=nav.statut)

            def wait_for_selector(self, s, **k):
                nav.attentes.append(s)

            def content(self):
                return nav.html

        class Contexte:
            def route(self, motif, fonction):
                nav.routes.append(fonction)

            def new_page(self):
                return Page()

            def close(self):
                nav.fermetures.append("contexte")

        return Contexte()


def test_charger_page():
    nav = FauxNavigateur()
    assert rss._charger_page(nav, "https://exemple.org/a", 1000) == "<html>ok</html>"
    assert nav.attentes == ["article"]
    assert nav.fermetures == ["contexte"]
    for type_ressource, attendu in (("image", "abort"), ("font", "abort"), ("media", "abort"), ("document", "continue")):
        vus = []
        nav.routes[0](SimpleNamespace(request=SimpleNamespace(resource_type=type_ressource),
                                      abort=lambda: vus.append("abort"), continue_=lambda: vus.append("continue")))
        assert vus == [attendu]


def test_charger_page_paywall_ferme_le_contexte():
    nav = FauxNavigateur(statut=402)
    with pytest.raises(rss.ErreurPaywall):
        rss._charger_page(nav, "https://exemple.org/a", 1000)
    assert nav.fermetures == ["contexte"]


def test_contourner_paywall(monkeypatch):
    urls = []

    def proxy(u, timeout=15):
        urls.append(u)
        if "12ft" in u:
            raise requests.HTTPError("429")
        return page()

    monkeypatch.setattr(rss, "_get_proxy", proxy)
    assert "réseaux" in rss._contourner_paywall("t", "https://exemple.org/a?b=1")
    assert urls[0] == "https://12ft.io/proxy?q=https%3A%2F%2Fexemple.org%2Fa%3Fb%3D1"
    assert urls[1] == "https://archive.ph/newest/https://exemple.org/a?b=1"


def test_contourner_paywall_en_echec(monkeypatch):
    monkeypatch.setattr(rss, "_get_proxy", lambda u, timeout=15: "<html></html>")
    assert rss._contourner_paywall("t", "https://exemple.org/a") is None


@pytest.fixture
def session_requests(monkeypatch):
    vus = []

    class Session:
        def get(self, url, **k):
            vus.append(k)
            return reponse("contenu", self.statut)

    Session.statut = 200
    monkeypatch.setattr(rss.requests, "Session", Session)
    return Session, vus


def test_get_proxy(session_requests):
    Session, vus = session_requests
    assert rss._get_proxy("https://12ft.io/x") == "contenu"
    assert vus[0]["timeout"] == 15
    Session.statut = 429
    with pytest.raises(requests.HTTPError):
        rss._get_proxy("https://12ft.io/x")


def test_get_proxy_verifie_tls(session_requests):
    rss._get_proxy("https://12ft.io/x")
    assert session_requests[1][0].get("verify", True) is True


# ── un article : cascade complète ────────────────────────────────────────────
ARTICLE = {"titre": "T", "lien": "https://exemple.org/a", "source": "S", "description": "mot " * 40}


def attendu(contenu):
    return {"titre": "T", "url": ARTICLE["lien"], "contenu": contenu, "source": "S"}


def leve(erreur):
    def f(*a, **k):
        raise erreur

    return f


def test_article_ok(monkeypatch):
    monkeypatch.setattr(rss, "telecharger_html", lambda u, cache: page())
    monkeypatch.setattr(rss, "_extraire_texte", lambda u, h: "corps")
    assert rss._telecharger_article(ARTICLE, {}) == attendu("corps")
    assert rss._stats_domaines["exemple.org"]["ok"] == 1


@pytest.mark.parametrize("proxy,contenu", [("via proxy", "via proxy"), (None, ("mot " * 40).strip())])
def test_article_paywall(monkeypatch, proxy, contenu):
    monkeypatch.setattr(rss, "telecharger_html", leve(rss.ErreurPaywall("403")))
    monkeypatch.setattr(rss, "_contourner_paywall", lambda t, u: proxy)
    assert rss._telecharger_article(ARTICLE, {}) == attendu(contenu)


def test_article_domaine_bloque_utilise_le_resume_rss(monkeypatch):
    monkeypatch.setattr(rss, "telecharger_html", leve(rss.DomaineBloque("x")))
    assert rss._telecharger_article(ARTICLE, {}) == attendu(("mot " * 40).strip())


@pytest.mark.parametrize("erreur", [RuntimeError("hs"), rss.ErreurPaywall("403"), rss.DomaineBloque("x")])
def test_article_perdu(monkeypatch, erreur):
    monkeypatch.setattr(rss, "telecharger_html", leve(erreur))
    monkeypatch.setattr(rss, "_contourner_paywall", lambda t, u: None)
    assert rss._telecharger_article({**ARTICLE, "description": ""}, {}) is None
    assert rss._stats_domaines["exemple.org"]["err"] == 1


def test_rapport_des_echecs(caplog):
    rss._enregistrer_stat("https://www.a.com/x", succes=False, raison="r")
    rss._enregistrer_stat("https://a.com/y", succes=True)
    rss._enregistrer_stat("https://b.com/y", succes=True)
    with caplog.at_level("INFO", logger="newsia"):
        rss._afficher_rapport()
    assert caplog.messages == ["Échecs par domaine : a.com 1/2"]


@pytest.fixture
def insertion(monkeypatch):
    from traitements.bdd import enregistrementArticle
    recus = []
    monkeypatch.setattr(enregistrementArticle, "ajouter_articles_batch", lambda a: recus.append(a) or [1])
    return recus


def test_ne_telecharge_que_la_selection(monkeypatch, insertion):
    vus = []
    monkeypatch.setattr(rss, "_telecharger_article",
                        lambda a, c: vus.append(a["lien"]) or (None if a["lien"] == "u3" else {"url": a["lien"]}))
    rss.telecharger_et_enregistrer([{"lien": u} for u in ("u1", "u2", "u3")], {"u1", "u3"})
    assert sorted(vus) == ["u1", "u3"]
    assert insertion == [[{"url": "u1"}]]


def test_un_article_en_erreur_n_arrete_pas(monkeypatch, insertion):
    def telecharger(a, c):
        if a["lien"] == "u1":
            raise RuntimeError("hs")
        return {"url": a["lien"]}

    monkeypatch.setattr(rss, "_telecharger_article", telecharger)
    rss.telecharger_et_enregistrer([{"lien": "u1"}, {"lien": "u2"}], {"u1", "u2"})
    assert insertion == [[{"url": "u2"}]]


# ── ZoneBourse ───────────────────────────────────────────────────────────────
def test_titre_zonebourse():
    assert rss._titre_article_zonebourse('<meta property="og:title" content=" Og "><h1>H</h1>') == "Og"
    assert rss._titre_article_zonebourse("<h1>Un <b>titre</b></h1>") == "Un titre"
    assert rss._titre_article_zonebourse("<p>rien</p>") is None


@pytest.mark.parametrize("html,attendu_date", [
    ('<meta property="article:published_time" content="2026-01-05T10:00:00+01:00">',
     datetime.fromisoformat("2026-01-05T10:00:00+01:00")),
    ('<meta property="article:published_time" content="pas une date">', None),
    ("<p></p>", None),
])
def test_date_zonebourse(html, attendu_date):
    assert rss._date_publication_zonebourse(html) == attendu_date


def test_nettoyer_verrous(tmp_path):
    for nom in ("SingletonLock", "SingletonCookie", "SingletonSocket", "autre"):
        (tmp_path / nom).write_text("")
    rss._nettoyer_verrous_profil(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["autre"]


class Cliquable:
    clics = 0

    def click(self, **k):
        self.clics += 1


def test_captcha_cloudflare():
    case = Cliquable()
    cadre = SimpleNamespace(url="https://challenges.cloudflare.com/x", wait_for_selector=lambda *a, **k: case)
    rss._gerer_captcha_cloudflare(SimpleNamespace(frames=[cadre]))
    bouton = Cliquable()
    rss._gerer_captcha_cloudflare(SimpleNamespace(frames=[], query_selector=lambda s: bouton))
    assert (case.clics, bouton.clics) == (1, 1)
    rss._gerer_captcha_cloudflare(SimpleNamespace(frames=None))  # ne lève jamais


class FauxZoneBourse:
    """Imite juste ce que la récupération de la une utilise de Playwright."""

    def __init__(self, html, une={"href": "https://www.zonebourse.com/actualite-bourse/x", "texte": "Secours\nsuite"},
                 echec_chargement=False):
        self.html, self.une, self.echec = html, une, echec_chargement
        self.ferme = False
        self.pages = []
        self.url = "https://www.zonebourse.com/"
        self.frames = []

    def __call__(self):
        faux = self

        class Gestionnaire:
            def __enter__(self):
                return SimpleNamespace(chromium=SimpleNamespace(launch_persistent_context=lambda **k: faux))

            def __exit__(self, *a):
                return False

        return Gestionnaire()

    def new_page(self):
        return self

    def route(self, *a):
        pass

    def goto(self, url, **k):
        if self.echec:
            raise TimeoutError("lent")
        self.url = url

    def wait_for_load_state(self, *a, **k):
        pass

    def query_selector(self, s):
        return None

    def wait_for_selector(self, *a, **k):
        return None

    def wait_for_function(self, *a, **k):
        return SimpleNamespace(json_value=lambda: self.une)

    def wait_for_timeout(self, ms):
        pass

    def content(self):
        return self.html

    def screenshot(self, path, **k):
        open(path, "w").close()

    def unroute_all(self, **k):
        pass

    def close(self):
        self.ferme = True


@pytest.fixture
def zonebourse(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rss, "_PROFIL_ZB", tmp_path / "profil")

    def brancher(faux):
        monkeypatch.setattr(rss, "sync_playwright", faux)
        return faux

    return brancher


def meta_date(date):
    return f'<meta property="article:published_time" content="{date.isoformat()}">'


def test_une_du_jour(zonebourse):
    date = datetime.now().astimezone()
    faux = zonebourse(FauxZoneBourse(page(entete=meta_date(date))))
    r = rss._recuperer_article_principal_zonebourse()
    assert r["titre"] == "Secours"
    assert r["source"] == "ZoneBourse - Une"
    assert r["lien"] == faux.une["href"]
    assert r["date_pub"] == date.isoformat()
    assert "réseaux" in r["contenu"]
    assert faux.ferme


def test_une_de_la_veille_ignoree(zonebourse):
    hier = datetime.now().astimezone() - timedelta(days=2)
    zonebourse(FauxZoneBourse(page(entete=meta_date(hier))))
    assert rss._recuperer_article_principal_zonebourse() is None


@pytest.mark.parametrize("options", [{"une": None}, {"echec_chargement": True}])
def test_une_introuvable_ou_page_lente(zonebourse, options):
    faux = zonebourse(FauxZoneBourse(page(), **options))
    assert rss._recuperer_article_principal_zonebourse() is None
    assert faux.ferme


def test_une_sans_contenu(zonebourse):
    zonebourse(FauxZoneBourse("<html></html>"))
    assert rss._recuperer_article_principal_zonebourse() is None


# ── navigateur, parallélisme et proxys ───────────────────────────────────────
def faux_playwright(monkeypatch, au_chargement=lambda: None):
    etat = {"ouverts": 0, "max": 0, "lancements": []}
    verrou = threading.Lock()

    class Navigateur(FauxNavigateur):
        def close(self):
            with verrou:
                etat["ouverts"] -= 1

    def lancer(**k):
        with verrou:
            etat["lancements"].append(k)
            etat["ouverts"] += 1
            etat["max"] = max(etat["max"], etat["ouverts"])
        au_chargement()
        return Navigateur()

    class Gestionnaire:
        def __enter__(self):
            return SimpleNamespace(chromium=SimpleNamespace(launch=lancer))

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(rss, "sync_playwright", Gestionnaire)
    return etat


def test_un_seul_chromium_a_la_fois(monkeypatch):
    etat = faux_playwright(monkeypatch, lambda: time.sleep(0.02))
    fils = [threading.Thread(target=rss.telecharger_avec_playwright, args=(f"https://exemple.org/{i}",))
            for i in range(5)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert (len(etat["lancements"]), etat["max"], etat["ouverts"]) == (5, 1, 0)


def test_telechargements_en_parallele(monkeypatch, insertion):
    ensemble = threading.Barrier(5, timeout=5)  # échoue si les 5 ne sont pas en cours en même temps
    monkeypatch.setattr(rss, "_telecharger_article", lambda a, c: ensemble.wait() and None)
    liens = [f"u{i}" for i in range(5)]
    rss.telecharger_et_enregistrer([{"lien": u} for u in liens], set(liens))
    assert not ensemble.broken


def test_referer_du_navigateur():
    nav = FauxNavigateur()
    rss._charger_page(nav, "https://exemple.org/a", 1000)
    assert nav.options["extra_http_headers"]["Referer"] == "https://www.google.com/"


def test_proxy_paywall_suit_les_redirections(session_requests):
    rss._get_proxy("https://12ft.io/x")
    assert session_requests[1][0]["allow_redirects"] is True


def test_chromium_filtre_et_sandbox(monkeypatch):
    etat = faux_playwright(monkeypatch)
    rss.telecharger_avec_playwright("https://exemple.org/a")
    options = etat["lancements"][0]
    assert options["proxy"]["server"].startswith("http://127.0.0.1:")
    assert options["proxy"]["bypass"] == "<-loopback>"
    assert options["chromium_sandbox"] is True
    assert not {"--no-sandbox", "--disable-setuid-sandbox"} & set(options["args"])


def test_requetes_par_le_proxy_filtrant(monkeypatch, session_requests):
    vus = []
    monkeypatch.setattr(rss._SESSION, "get", lambda u, **k: vus.append(k) or reponse(page()))
    rss.telecharger_html("https://exemple.org/a")
    rss._get_proxy("https://12ft.io/x")
    for k in (vus[0], session_requests[1][0]):
        assert k["proxies"]["https"].startswith("http://127.0.0.1:")


def test_flux_lu_avec_un_delai_maximal(monkeypatch):
    vus = []
    monkeypatch.setattr(rss._SESSION, "get", lambda u, **k: vus.append(k) or reponse(flux_xml()))
    lire(F)
    assert vus[0]["timeout"] == rss.TIMEOUT_FLUX


def test_horloge_en_avance_toleree(flux):
    flux[F["lien"]] = flux_xml({"lien": "https://a.example/1", "date": MAINTENANT + timedelta(hours=1)},
                               {"titre": "x", "lien": "https://a.example/2", "date": MAINTENANT + timedelta(hours=3)})
    assert [a["lien"] for a in lire(F)] == ["https://a.example/1"]


def test_capture_de_debug_hors_du_dossier_courant(zonebourse, tmp_path, monkeypatch):
    dossier = tmp_path / "debug"
    dossier.mkdir()
    monkeypatch.setenv("DEBUG_DIR", str(dossier))
    zonebourse(FauxZoneBourse(page(), echec_chargement=True))
    assert rss._recuperer_article_principal_zonebourse() is None
    assert (dossier / "debug_timeout.png").exists() and not (tmp_path / "debug_timeout.png").exists()


def test_extraction_sans_telechargement_d_images(monkeypatch):
    vus = []
    reel = rss.NewspaperArticle
    monkeypatch.setattr(rss, "NewspaperArticle", lambda url, **k: vus.append(k) or reel(url, **k))
    rss._extraire_texte("https://exemple.org/a", page(entete='<meta property="og:image" content="http://127.0.0.1/i.png">'))
    assert vus == [{"fetch_images": False}]


def test_flux_refuse_au_navigateur_relu_comme_lecteur(flux, monkeypatch):
    vus = []
    contenu = flux_xml({"lien": "https://a.example/1", "date": MAINTENANT - timedelta(hours=1)})
    monkeypatch.setattr(rss._SESSION, "get", lambda u, **k: reponse("", 403))
    monkeypatch.setattr(rss.requests, "get", lambda u, **k: vus.append(k) or reponse(contenu))
    assert [a["lien"] for a in lire(F)] == ["https://a.example/1"]
    assert vus[0]["proxies"] == rss.reseau.proxies() and vus[0]["timeout"] == rss.TIMEOUT_FLUX
    assert vus[0]["headers"]["User-Agent"] == feedparser.USER_AGENT
