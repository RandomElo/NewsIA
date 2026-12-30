"""
Filtre des liens venant des flux (V1) : syntaxe à l'ingestion, adresses à la connexion,
redirections et navigateur compris, par le proxy filtrant local.
"""
import http.server
import socket
import threading

import pytest
import requests

from traitements.rss import reseau, rss

@pytest.mark.parametrize("lien", [
    "file:///etc/passwd", "ftp://exemple.org/a", "javascript:alert(1)", "data:text/html,x", "", "http://",
    "http://localhost/", "http://LOCALHOST./", "http://127.0.0.1:5432/", "http://127.1/", "http://2130706433/",
    "http://0x7f000001/", "http://0.0.0.0/", "http://10.0.0.1/", "http://172.16.0.1/", "http://192.168.0.1/",
    "http://169.254.169.254/latest/meta-data", "http://100.64.0.8:8100/", "http://[::1]/",
    "http://[::]/", "http://[fe80::1]/", "http://[fd00::1]/", "http://[::ffff:127.0.0.1]/",
    "http://[::ffff:192.168.1.1]/", "http://news.home/", "http://bourse.HOME./x", "http://nas.local/",
    "http://x.internal/", "http://postgres:5432/", "http://litellm:4000/", "http://utilisateur@127.0.0.1/",
    "http://exemple.org@192.168.0.1/", "http://[", "http://exemple.org:99999/",
])
def test_lien_refuse(lien):
    assert reseau.lien_autorise(lien) is False


@pytest.mark.parametrize("lien", [
    "https://www.lemonde.fr/a?b=1", "http://exemple.org:8080/x", "http://8.8.8.8/", "https://[2001:4860:4860::8888]/",
])
def test_lien_accepte(lien):
    assert reseau.lien_autorise(lien) is True


@pytest.mark.parametrize("adresses", [
    ["127.0.0.1"], ["192.168.1.31"], ["100.64.0.8"], ["169.254.1.1"], ["::1"], ["fe80::1"], ["fd12::1"],
    ["93.184.216.34", "10.0.0.1"],
])
def test_nom_qui_pointe_vers_l_interne(monkeypatch, adresses):
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", (ip, p)) for ip in adresses])
    with pytest.raises(reseau.LienInterdit):
        reseau.adresses_publiques("piege.exemple.org", 80)


def test_nom_public(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, *a, **k: [(2, 1, 6, "", ("93.184.216.34", p))])
    assert reseau.adresses_publiques("exemple.org", 443) == ["93.184.216.34"]


# ── proxy filtrant, avec de vrais serveurs locaux ────────────────────────────
def serveur(repondre):
    vus = []

    class Gestionnaire(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            vus.append(self.path)
            statut, entetes, corps = repondre(self.path)
            self.send_response(statut)
            for nom, valeur in entetes.items():
                self.send_header(nom, valeur)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *a):
            pass

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Gestionnaire)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, vus


HTML = {"Content-Type": "text/html; charset=utf-8"}


@pytest.fixture
def monde(monkeypatch):
    """« public.example » est un site public (servi en local) ; tout le reste suit les vraies règles."""
    interne, vus_interne = serveur(lambda chemin: (200, HTML, b"<article>SECRET</article>"))
    cible = f"http://127.0.0.1:{interne.server_port}/secret"

    def site(chemin):
        if chemin.endswith("/redirige"):
            return 302, {"Location": cible}, b""
        if chemin.endswith("/saut"):
            return 301, {"Location": "/redirige"}, b""
        if chemin.endswith("/sous-ressources"):
            page = (f"<article>public<iframe src='{cible}'></iframe><script>fetch('{cible}').catch(()=>0)</script>"
                    f"<script src='http://localhost:{interne.server_port}/s.js'></script></article>")
            return 200, HTML, page.encode()
        return 200, HTML, b"<article>public</article>"

    public, vus_public = serveur(site)
    reel = reseau.adresses_publiques
    monkeypatch.setattr(reseau, "adresses_publiques",
                        lambda h, p: ["127.0.0.1"] if h == "public.example" else reel(h, p))
    for variable in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(variable, raising=False)
    yield f"http://public.example:{public.server_port}", cible, vus_interne
    interne.shutdown()
    public.shutdown()


def par_le_proxy(url, **k):
    proxy = reseau.demarrer_proxy()
    return requests.get(url, proxies={"http": proxy, "https": proxy}, timeout=5, **k)


def test_proxy_laisse_passer_le_public(monde):
    public, _, _ = monde
    r = par_le_proxy(public + "/a")
    assert r.status_code == 200 and "public" in r.text


@pytest.mark.parametrize("chemin", ["/redirige", "/saut"])
def test_redirection_interne_bloquee(monde, chemin):
    public, _, vus_interne = monde
    assert par_le_proxy(public + chemin).status_code == 451
    assert vus_interne == []


def test_acces_direct_interne_bloque(monde):
    _, cible, vus_interne = monde
    assert par_le_proxy(cible).status_code == 451
    with pytest.raises(requests.RequestException):
        par_le_proxy(cible.replace("http:", "https:"))  # CONNECT refusé
    assert vus_interne == []


@pytest.mark.parametrize("chemin", ["/redirige", "/sous-ressources"])
def test_chromium_ne_joint_pas_l_interne(monde, chemin):
    public, _, vus_interne = monde
    html = rss.telecharger_avec_playwright(public + chemin, timeout_ms=15_000)
    assert "SECRET" not in html
    assert vus_interne == []


def test_chromium_charge_le_public(monde):
    public, _, _ = monde
    assert "public" in rss.telecharger_avec_playwright(public + "/a", timeout_ms=15_000)


def test_telecharger_html_refuse_un_lien_interne(monkeypatch):
    monkeypatch.setattr(rss, "telecharger_avec_playwright", lambda u: pytest.fail("navigateur lancé"))
    monkeypatch.setattr(rss._SESSION, "get", lambda *a, **k: pytest.fail("requête partie"))
    for url in ("http://litellm:4000/", "file:///etc/passwd", "http://169.254.169.254/"):
        with pytest.raises(reseau.LienInterdit):
            rss.telecharger_html(url)


def test_session_discrete_passe_aussi_par_le_filtre(monde):
    public, _, vus_interne = monde
    r = rss._SESSION.get(public + "/redirige", proxies=reseau.proxies(), timeout=5)
    assert r.status_code == 451 and vus_interne == []
    with pytest.raises(reseau.LienInterdit):
        rss.telecharger_html(public + "/redirige")
