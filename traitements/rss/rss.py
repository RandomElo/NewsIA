"""
Récupération d'articles RSS avec contournement anti-scraping.

Stratégie de fetch en cascade :
  1. Cache mémoire partagé (évite de télécharger deux fois la même URL)
  2. Requête HTTP discrète (headers identiques à un vrai Chrome)
  3. Playwright Chromium headless (si JS requis ou anti-bot détecté)
  4. Proxies publics (12ft.io, archive.ph) en cas de paywall
  5. Résumé RSS comme dernier recours

Installation :
    pip install --require-hashes -r traitements/requirements.txt
    playwright install chromium
"""

import hashlib
import json
import os
import tempfile
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Optional
from urllib.parse import urlparse
from pathlib import Path
from stealth_requests import StealthSession
from bs4 import BeautifulSoup
import feedparser
from newspaper import Article as NewspaperArticle
import requests

from playwright.sync_api import sync_playwright

from traitements.journal import log
from traitements.rss import reseau

MODE = "production"  # production : articles publiés depuis la veille 06:01 UTC ; dev : uniquement ceux de la veille

# ── Chargement de la configuration RSS ───────────────────────────────────────
BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
FILE_PATH = os.path.join(BASE_DIR, "fluxRSS.json")

with open(FILE_PATH, "r", encoding="utf-8") as f:
    _data = json.load(f)

_actualites        = _data[0].get("actualites", {})
FLUX_TECHNOLOGIE   = _actualites.get("technologies", [])
FLUX_GEOPOLITIQUE  = _actualites.get("geopolitique", [])
FLUX_IA            = _actualites.get("ia", [])
FLUX_CYBERSECURITE = _actualites.get("cybersecurite", [])
FLUX_FRANCE        = _actualites.get("france", [])
FLUX_FINANCE       = _data[0].get("finances", [])

ALL_FLUX = [
    FLUX_TECHNOLOGIE,
    FLUX_GEOPOLITIQUE,
    FLUX_IA,
    FLUX_CYBERSECURITE,
    FLUX_FRANCE,
    # FLUX_FINANCE,
]

_CODES_PAYWALL = {401, 402, 403}
TIMEOUT_FLUX = 20                  # secondes : un flux muet ne doit pas bloquer le cron
AVANCE_TOLEREE = timedelta(hours=2)  # certains flux ont une horloge en avance
_SESSION = StealthSession()


class ErreurPaywall(Exception):
    pass


class DomaineBloque(ValueError):
    pass


# ── ZoneBourse : article principal de la page d'accueil ──────────────────────
ZONEBOURSE_URL                     = "https://www.zonebourse.com/"
_SELECTEUR_COOKIE_ZB               = "#didomi-notice-agree-button"

# La une est repérée par sa taille, pas par ses classes CSS : ZoneBourse renomme les classes
# de sa grille (c-12 cm-8 mb-m-15 pos-1 pos-m-2 jusqu'au 13/10, puis c-12 cxs-6 cs-8 mb-s-15
# pos-1 pos-s-2), ce qui cassait la collecte sans erreur. Parmi les liens d'articles visibles
# en haut de la page, la une est celle qui occupe la plus grande surface.
_JS_LIEN_UNE_ZB = """() => {
    const candidats = [];
    for (const a of document.querySelectorAll("a[href*='/actualite-bourse/']")) {
        const r = a.getBoundingClientRect();
        if (r.width < 50 || r.height < 50 || r.top > 2000) continue;
        candidats.push({ href: a.href, texte: a.innerText.trim(), surface: r.width * r.height });
    }
    candidats.sort((x, y) => y.surface - x.surface);
    return candidats[0] || null;
}"""

_PROFIL_ZB = Path("./storage/browser-profile")


def _titre_article_zonebourse(html: str) -> Optional[str]:
    """Titre de la page article : balise og:title, sinon premier <h1>."""
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.find("meta", property="og:title")
    if meta and meta.get("content", "").strip():
        return meta["content"].strip()
    h1 = soup.find("h1")
    return h1.get_text(" ", strip=True) if h1 else None


def _date_publication_zonebourse(html: str) -> Optional[datetime]:
    """Date de la balise <meta property="article:published_time"> de la page article."""
    meta = BeautifulSoup(html, "html.parser").find("meta", property="article:published_time")
    try:
        return datetime.fromisoformat(meta["content"]) if meta else None
    except ValueError:
        return None


def _nettoyer_verrous_profil(profil_dir: Path) -> None:
    """
    Supprime les fichiers de verrou Chromium pouvant rester après un
    lancement interrompu (crash, kill -9, erreur $DISPLAY, etc.).
    Sans ça, launch_persistent_context peut se fermer immédiatement
    ('Target page, context or browser has been closed').
    """
    for nom in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        f = profil_dir / nom
        try:
            if f.exists() or f.is_symlink():
                f.unlink()
                log.debug("[*] ZoneBourse — verrou %s supprimé", nom)
        except Exception as e:
            log.warning("[!] ZoneBourse — impossible de supprimer %s : %s", nom, e)


def _gerer_captcha_cloudflare(page) -> None:
    """
    Détecte et tente de contourner un challenge Cloudflare Turnstile,
    reprend la logique de la version JS qui fonctionne.
    """
    try:
        cf_frame = next(
            (f for f in page.frames if "cloudflare" in f.url or "challenges" in f.url),
            None,
        )
        if cf_frame:
            log.warning("[!] ZoneBourse — Captcha Cloudflare détecté, tentative de clic")
            checkbox = cf_frame.wait_for_selector(
                "input[type='checkbox'], .mark", timeout=4_000
            )
            if checkbox:
                checkbox.click()
                log.debug("[*] ZoneBourse — clic captcha effectué")
        else:
            captcha_btn = page.query_selector(
                "button:has-text('Accepter & Fermer'), "
                "button:has-text('Verify you are human'), "
                "#challenge-stage input"
            )
            if captcha_btn:
                captcha_btn.click()
                log.debug("[*] ZoneBourse — clic bouton de vérification effectué")
    except Exception:
        log.debug("[*] ZoneBourse — aucun captcha Cloudflare réactif détecté")


def _recuperer_article_principal_zonebourse() -> Optional[dict]:
    """
    Récupère le titre + contenu de l'article 'à la une' sur la page d'accueil de ZoneBourse.
    """
    titre = None
    lien = None
    html = None

    _PROFIL_ZB.mkdir(parents=True, exist_ok=True)
    _nettoyer_verrous_profil(_PROFIL_ZB)

    contexte = None

    try:
        with sync_playwright() as pw:
            contexte = pw.chromium.launch_persistent_context(
                user_data_dir=str(_PROFIL_ZB),
                headless=False,  # confirmé fonctionnel sous xvfb-run
                chromium_sandbox=True,
                proxy=reseau.proxy_navigateur(),
                viewport={"width": 1920, "height": 1080},
                locale="fr-FR",
                extra_http_headers={"Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7"},
                args=[
                    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                    "--no-first-run",
                    "--disable-blink-features=AutomationControlled",
                ],
            )

            try:
                page = contexte.pages[0] if contexte.pages else contexte.new_page()

                # Bloque images/fonts/médias pour accélérer le chargement sur un Pi
                page.route(
                    "**/*",
                    lambda route: (
                        route.abort()
                        if route.request.resource_type in ("image", "font", "media")
                        else route.continue_()
                    ),
                )

                log.debug("[*] ZoneBourse — chargement page d'accueil")
                try:
                    page.goto(ZONEBOURSE_URL, wait_until="commit", timeout=90_000)
                except Exception:
                    try:
                        dossier = Path(os.getenv("DEBUG_DIR") or tempfile.gettempdir())
                        page.screenshot(path=str(dossier / "debug_timeout.png"), full_page=True)
                        (dossier / "debug_timeout.html").write_text(page.content(), encoding="utf-8")
                        log.error(f"[!] ZoneBourse — timeout au chargement, capture dans {dossier}")
                    except Exception:
                        log.error("[!] ZoneBourse — timeout au chargement, capture impossible")
                    raise

                # Ne pas bloquer sur domcontentloaded si la page reste "active"
                # en arrière-plan (trackers, websockets) alors que le DOM visible
                # est déjà prêt. On tente, mais on continue en cas de timeout.
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=15_000)
                except Exception:
                    log.debug("[*] ZoneBourse — domcontentloaded non atteint, on continue (contenu probablement déjà présent)")

                # 1. Gestion Cloudflare (reprise de la version JS)
                log.debug("[*] ZoneBourse — vérification captcha Cloudflare")
                _gerer_captcha_cloudflare(page)

                # 2. Gestion de la bannière cookie Didomi
                try:
                    bouton_cookie = page.wait_for_selector(
                        _SELECTEUR_COOKIE_ZB, state="visible", timeout=10_000
                    )
                    if bouton_cookie:
                        bouton_cookie.click(force=True)
                        log.debug("[*] ZoneBourse — cookies acceptés")
                except Exception:
                    log.debug("[*] ZoneBourse — aucune bannière cookie détectée")

                # 3. Détection de l'article principal (le plus grand lien d'article)
                # Attente sur le calcul lui-même : le premier lien d'article du DOM est
                # un lien de menu caché, une attente « visible » sur le sélecteur échouerait
                une = None
                try:
                    une = page.wait_for_function(_JS_LIEN_UNE_ZB, timeout=15_000).json_value()
                except Exception:
                    pass
                if not une:
                    log.warning("[!] ZoneBourse — article principal introuvable")
                    return None

                # Titre de secours pris sur la tuile de la home, si la page article n'en donne pas
                titre_fallback = une["texte"].split("\n")[0].strip()
                log.debug("[*] ZoneBourse — une : %s", une["href"])

                # 4. Navigation vers la page d'article
                try:
                    page.goto(une["href"], wait_until="domcontentloaded", timeout=30_000)
                except Exception:
                    log.debug("[*] ZoneBourse — domcontentloaded non atteint sur l'article, on continue")

                # Petite pause pour laisser le temps au contenu de se stabiliser
                page.wait_for_timeout(1_500)

                lien = page.url
                html = page.content()
                titre = _titre_article_zonebourse(html) or titre_fallback
            finally:
                # Fermeture tant que Playwright tourne encore : sinon les handlers de
                # page.route() sont coupés en plein vol (CancelledError / TargetClosedError)
                try:
                    contexte.unroute_all(behavior="ignoreErrors")
                    for p_ouverte in contexte.pages:
                        p_ouverte.unroute_all(behavior="ignoreErrors")
                    contexte.close()
                    log.debug("[*] ZoneBourse — contexte fermé proprement")
                except Exception:
                    pass

    except Exception as e:
        log.error("[!] ZoneBourse — échec récupération article principal : %s", e)
        return None

    if not html or not lien:
        return None

    # Le matin, le week-end ou un jour férié, la une est encore l'article de la veille
    # au soir : on ne garde que les articles publiés aujourd'hui, sinon ils sont
    # comptés dans le résumé du jour.
    date_pub = _date_publication_zonebourse(html)
    if date_pub and date_pub.astimezone().date() < datetime.now().date():
        log.debug("[*] ZoneBourse — une du %s ignorée (pas du jour)", date_pub.strftime("%d/%m %H:%M"))
        return None

    contenu = _extraire_texte(lien, html)
    if not contenu:
        log.warning("[!] ZoneBourse — contenu vide après extraction")
        return None

    return {
        "titre":       titre,
        "lien":        lien,
        "source":      "ZoneBourse - Une",
        "description": "",
        "date_pub":    (date_pub or datetime.now(timezone.utc)).isoformat(),
        "contenu":     contenu,
    }

# ── Playwright ────────────────────────────────────────────────────────────────
# Un Chromium monte à ~300 Mo sur une page d'actualité : un seul à la fois, fermé dès la
# page récupérée (pic mesuré : 411 Mo avec 1 navigateur, 634 Mo avec 2). Avant, chaque
# thread gardait le sien ouvert jusqu'à la fin du processus, et 5 navigateurs faisaient
# dépasser la limite mémoire du conteneur (traitement de 23h50 tué par l'OOM killer les
# 07/10 et 08/10). Playwright n'est qu'un secours quand le téléchargement HTTP échoue.
_NAVIGATEURS_SIMULTANES = threading.BoundedSemaphore(1)
_RESSOURCES_IGNOREES = {"image", "media", "font"}

_SELECTEURS_PAR_DOMAINE: dict[str, list[str]] = {
    "fr.investing.com": ["#article", "[class*='article']", "article"],
    "investing.com":    ["#article", "[class*='article']", "article"],
    "theverge.com":     [".duet--article--article-body-component", "article", "main"],
    "cbc.ca":           ["[class*='detail']", "[class*='story']", "article", "main"],
}

_DOMAINES_BLOQUES_IP = {"zonebourse.com"}


def telecharger_avec_playwright(url: str, timeout_ms: int = 35_000) -> str:
    with _NAVIGATEURS_SIMULTANES, sync_playwright() as pw:
        navigateur = pw.chromium.launch(
            headless=True,
            chromium_sandbox=True,
            proxy=reseau.proxy_navigateur(),
            args=["--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                  "--disable-blink-features=AutomationControlled",
                  "--disable-gpu", "--disable-extensions"],
        )
        try:
            return _charger_page(navigateur, url, timeout_ms)
        finally:
            navigateur.close()


def _charger_page(navigateur, url: str, timeout_ms: int) -> str:
    contexte = navigateur.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        locale="fr-FR",
        extra_http_headers={
            "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://www.google.com/",
        },
    )
    # Seul le HTML est lu : ne pas charger images, vidéos et polices divise la mémoire de Chromium
    contexte.route("**/*", lambda route: route.abort()
                   if route.request.resource_type in _RESSOURCES_IGNOREES else route.continue_())
    try:
        page = contexte.new_page()
        page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver',  { get: () => undefined });
            Object.defineProperty(navigator, 'plugins',    { get: () => [1, 2, 3] });
            Object.defineProperty(navigator, 'languages',  { get: () => ['fr-FR', 'fr'] });
            window.chrome = { runtime: {} };
            document.cookie = "euconsent-v2=1; path=/";
            document.cookie = "cookieconsent_status=dismiss; path=/";
        """)
        reponse = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        if reponse and reponse.status in _CODES_PAYWALL:
            raise ErreurPaywall(f"Playwright HTTP {reponse.status} pour {url}")
        hote = (urlparse(url).hostname or "").removeprefix("www.")
        selecteurs = _SELECTEURS_PAR_DOMAINE.get(hote) or ["article", "main", ".article-body", "#content"]
        for selecteur in selecteurs:
            try:
                page.wait_for_selector(selecteur, timeout=4_000)
                break
            except Exception:
                pass
        return page.content()
    finally:
        contexte.close()


# ── Détection blocage / contenu parasite ─────────────────────────────────────
def _page_bloquee(html: str) -> bool:
    signaux = [
        "cf-browser-verification", "challenge-running", "captcha",
        "Access Denied", "bot protection", "DDoS protection",
        "Enable JavaScript", "Please verify you are a human",
    ]
    html_min = html.lower()
    return any(s.lower() in html_min for s in signaux)


def _contenu_parasite(texte: str) -> bool:
    signaux = [
        "contenus non personnalisés dépendent", "annonces non personnalisées",
        "avant de continuer vers google", "google ireland limited",
        "we use cookies to", "accept all cookies",
        "en cliquant sur accepter",
    ]
    return len(texte) < 800 and any(s in texte.lower() for s in signaux)


# ── Téléchargement HTML ───────────────────────────────────────────────────────
def telecharger_html(url: str, cache: Optional[dict] = None) -> str:
    reseau.exiger_lien_autorise(url)
    if cache and url in cache:
        return cache[url]

    hote = (urlparse(url).hostname or "").removeprefix("www.")
    if hote in _DOMAINES_BLOQUES_IP:
        raise DomaineBloque(f"Domaine bloqué par IP : {hote}")

    html: Optional[str] = None
    try:
        reponse = _SESSION.get(url, timeout=15, proxies=reseau.proxies())
        if getattr(reponse, "headers", {}).get(reseau.ENTETE_BLOQUE):
            raise reseau.LienInterdit(f"Redirection interne refusée : {url[:200]}")
        if reponse.status_code in _CODES_PAYWALL:
            raise ErreurPaywall(f"HTTP {reponse.status_code}")
        reponse.raise_for_status()
        html = reponse.text
        if _page_bloquee(html):
            raise ValueError("Anti-bot détecté")
    except (ErreurPaywall, reseau.LienInterdit):
        raise
    except Exception:
        html = telecharger_avec_playwright(url)

    if cache is not None and html:
        cache[url] = html
    return html


# ── Extraction texte ──────────────────────────────────────────────────────────
def _extraire_texte(url: str, html: str) -> Optional[str]:
    # fetch_images=False : sinon newspaper télécharge les images de la page, hors du filtre de liens
    article = NewspaperArticle(url, fetch_images=False)
    article.download(input_html=html)
    article.parse()
    texte = article.text or ""

    hote = (urlparse(url).hostname or "").removeprefix("www.")
    if len(texte) < 200 and hote in _SELECTEURS_PAR_DOMAINE:
        soupe = BeautifulSoup(html, "html.parser")
        candidats = (
            noeud.get_text(separator=" ", strip=True)
            for selecteur in _SELECTEURS_PAR_DOMAINE[hote]
            if (noeud := soupe.select_one(selecteur))
        )
        texte = max(candidats, key=len, default=texte)

    if _contenu_parasite(texte):
        return None
    return texte if len(texte) > 80 else None


# ── Paywall proxies ───────────────────────────────────────────────────────────
def _get_proxy(url_proxy: str, timeout: int = 15) -> str:
    reponse = requests.Session().get(url_proxy, timeout=timeout, allow_redirects=True,
                                     proxies=reseau.proxies())
    if reponse.status_code == 429:
        raise requests.HTTPError(f"429 Rate limit", response=reponse)
    reponse.raise_for_status()
    return reponse.text


def _contourner_paywall(titre: str, url: str) -> Optional[str]:
    from urllib.parse import quote
    proxies = [
        (f"https://12ft.io/proxy?q={quote(url, safe='')}", "12ft.io"),
        (f"https://archive.ph/newest/{url}",               "archive.ph"),
    ]
    for url_proxy, _ in proxies:
        try:
            html = _get_proxy(url_proxy)
            texte = _extraire_texte(url, html)
            if texte and len(texte) > 200:
                return texte
        except Exception:
            pass
    return None


def _nettoyer_resume_rss(resume_rss: str) -> Optional[str]:
    if not resume_rss:
        return None
    from html import unescape
    import re
    texte = re.sub(r"<[^>]+>", " ", unescape(resume_rss)).strip()
    texte = re.sub(r"\s+", " ", texte)
    return texte if len(texte) > 80 else None


# ── Modèles ───────────────────────────────────────────────────────────────────
def analyser_date(chaine_date: str) -> Optional[datetime]:
    for parseur in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            return parseur(chaine_date)
        except Exception:
            pass
    return None


# ── Stats ─────────────────────────────────────────────────────────────────────
_stats_domaines: dict = defaultdict(lambda: {"ok": 0, "err": 0, "raisons": defaultdict(int)})
_verrou_stats = threading.Lock()


def _domaine(url: str) -> str:
    return (urlparse(url).hostname or url).removeprefix("www.")


def _enregistrer_stat(url: str, succes: bool, raison: str = "") -> None:
    d = _domaine(url)
    with _verrou_stats:
        if succes:
            _stats_domaines[d]["ok"] += 1
        else:
            _stats_domaines[d]["err"] += 1
            if raison:
                _stats_domaines[d]["raisons"][raison] += 1


def _afficher_rapport() -> None:
    """Une seule ligne listant les domaines en échec (les domaines sans erreur sont omis)."""
    echecs = sorted(
        ((d, s["ok"], s["err"]) for d, s in _stats_domaines.items() if s["err"]),
        key=lambda x: -x[2],
    )
    if echecs:
        log.info("Échecs par domaine : " + ", ".join(f"{d} {err}/{ok + err}" for d, ok, err in echecs))


# ── Phase 1 : récupération des titres RSS ────────────────────────────────────
def _dans_la_fenetre(dt: datetime, maintenant: datetime) -> bool:
    """production : depuis la veille 06:01 UTC ; dev : uniquement la veille."""
    if MODE == "production":
        limite = (maintenant - timedelta(days=1)).replace(hour=6, minute=1, second=0, microsecond=0)
        return limite <= dt <= maintenant + AVANCE_TOLEREE
    if MODE == "dev":
        return dt.date() == (maintenant - timedelta(days=1)).date()
    return True


def _lire_flux(url: str):
    reponse = _SESSION.get(url, timeout=TIMEOUT_FLUX, proxies=reseau.proxies())
    if reponse.status_code >= 400 and reponse.status_code != reseau.STATUT_BLOQUE:
        # Certains sites (Schneier) refusent le client qui imite un navigateur, pas un lecteur de flux
        reponse = requests.get(url, timeout=TIMEOUT_FLUX, proxies=reseau.proxies(),
                               headers={"User-Agent": feedparser.USER_AGENT})
    reponse.raise_for_status()
    return feedparser.parse(reponse.content)


def _recuperer_titres_flux(elements: list[dict]) -> list[dict]:
    """Récupère les titres RSS d'une liste de sources, sans télécharger le contenu."""
    articles = []
    for element in elements:
        try:
            flux = _lire_flux(element["lien"])
        except Exception as e:
            log.warning(f"Flux {element['lien']} ignoré : {e}")
            continue

        source = element.get("source") or (urlparse(element["lien"]).hostname or element["lien"])

        for entree in flux.entries:
            try:
                titre    = entree.get("title", "Sans titre")
                lien     = entree.get("link", "")
                desc     = (
                    entree.get("summary")
                    or entree.get("description")
                    or entree.get("content", [{}])[0].get("value", "")
                    or ""
                )
                if not reseau.lien_autorise(lien):
                    continue

                
                date_pub = entree.get("published") or entree.get("updated") or ""

                dt = analyser_date(date_pub)

                if dt is None:
                    continue

                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)

                if not _dans_la_fenetre(dt, datetime.now(timezone.utc)):
                    continue

                articles.append({
                    "titre":       titre,
                    "lien":        lien,
                    "source":      source,
                    "description": desc,
                    "date_pub":    date_pub,
                })
            except Exception:
                continue
    return articles


def recuperer_articles_du_jour() -> list[dict]:
    """
    Phase 1 — Parse tous les flux RSS en parallèle, + article principal ZoneBourse.
    Retourne les articles du jour sous forme de list[dict].
    Aucun contenu n'est téléchargé pour les flux RSS classiques à ce stade
    (sauf ZoneBourse, dont le contenu est déjà inclus).
    """
    tous = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        futurs = {executor.submit(_recuperer_titres_flux, flux): "rss" for flux in ALL_FLUX}
        futurs[executor.submit(_recuperer_article_principal_zonebourse)] = "zonebourse"

        for futur in as_completed(futurs):
            type_tache = futurs[futur]
            try:
                resultat = futur.result()
                if type_tache == "zonebourse":
                    if resultat:
                        tous.append(resultat)
                else:
                    tous.extend(resultat)
            except Exception as e:
                log.error("Erreur récupération flux (%s) : %s", type_tache, e)

    return tous

# ── Phase 2 : téléchargement des articles sélectionnés ───────────────────────
def _resultat(article: dict, contenu: Optional[str]) -> Optional[dict]:
    """Article enrichi et compté comme réussi ; None sans contenu."""
    if not contenu:
        return None
    _enregistrer_stat(article["lien"], succes=True)
    return {"titre": article["titre"], "url": article["lien"], "contenu": contenu, "source": article["source"]}


def _telecharger_article(article: dict, cache: dict) -> Optional[dict]:
    """
    Télécharge et extrait le contenu d'un article.
    Cascade : HTTP → Playwright → proxies → résumé RSS.
    Retourne le dict enrichi avec 'contenu', ou None si échec.
    """
    url = article["lien"]
    resultat = None
    try:
        resultat = _resultat(article, _extraire_texte(url, telecharger_html(url, cache=cache)))
    except ErreurPaywall:
        resultat = (_resultat(article, _contourner_paywall(article["titre"], url))
                    or _resultat(article, _nettoyer_resume_rss(article.get("description", ""))))
    except DomaineBloque:
        resultat = _resultat(article, _nettoyer_resume_rss(article.get("description", "")))
    except Exception as e:
        log.debug("Échec %s : %s", url, e)

    if resultat is None:
        _enregistrer_stat(url, succes=False, raison="contenu vide")
    return resultat


def telecharger_et_enregistrer(
    articles: list[dict],
    urls_selectionnees: set[str],
) -> list[int]:
    """
    Phase 2 — Télécharge uniquement les articles dont l'URL est dans urls_selectionnees.
    Scrape en parallèle, puis insère en batch dans la BDD avec embeddings.
    Retourne les ids insérés.
    """
    from traitements.bdd.enregistrementArticle import ajouter_articles_batch

    a_telecharger = [a for a in articles if a["lien"] in urls_selectionnees]

    cache_partage: dict = {}
    articles_ok = []

    with ThreadPoolExecutor(max_workers=5) as executor:
        futurs = {
            executor.submit(_telecharger_article, article, cache_partage): article
            for article in a_telecharger
        }
        for futur in as_completed(futurs):
            try:
                resultat = futur.result()
            except Exception as e:
                log.error(f"Article ignoré {futurs[futur]['lien']} : {e}")
                continue
            if resultat:
                articles_ok.append(resultat)

    log.info(f"Téléchargement : {len(articles_ok)}/{len(a_telecharger)} articles récupérés")
    _afficher_rapport()

    return ajouter_articles_batch(articles_ok)