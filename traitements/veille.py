"""
Veille technologique : lit les flux RSS de config/veille.py, traduit en français le titre et la
description des nouveaux articles (un seul appel LLM par passage) et les enregistre dans veille_articles.
Pas de résumé : l'appli ouvre directement l'article d'origine.
Lancement : python -m traitements.veille
"""
import calendar
import json
import os
from datetime import datetime, timedelta, timezone

import feedparser
import requests
from bs4 import BeautifulSoup

from traitements.bdd.connexion import get_connection
from traitements.config.veille import AGE_MAX_JOURS, CONSERVATION_JOURS, PAR_SOURCE, SOURCES
from traitements.journal import log
from traitements.llm.client import appeler_chat

MODEL = os.getenv("VEILLE_MODELE", "gpt-6-luna")
LONGUEUR_DESCRIPTION = 280
LOT = 20  # articles traduits par appel

INSTRUCTION = """Tu traduis en français des titres et descriptions d'articles de veille technologique.
Tu reçois un tableau JSON [{"i": 0, "titre": "...", "description": "..."}].
Réponds uniquement par un tableau JSON [{"i": 0, "titre": "...", "description": "..."}] au même ordre, avec le même i.
Règles : traduction fidèle et naturelle, ne résume pas, ne rallonge pas, garde tels quels les noms propres,
produits, versions et termes techniques usuels. Si une description est vide, laisse-la vide.
Pas de mise en forme, pas de texte hors du JSON."""


def creer_table() -> None:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS veille_articles (
                id SERIAL PRIMARY KEY,
                url TEXT NOT NULL UNIQUE,
                titre TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL,
                categorie TEXT NOT NULL,
                date_publication TIMESTAMP NOT NULL,
                date_ajout TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_veille_date ON veille_articles (date_publication DESC)")
        conn.commit()
    finally:
        cursor.close()
        conn.close()


def nettoyer_texte(html: str, longueur: int = LONGUEUR_DESCRIPTION) -> str:
    texte = BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)
    texte = " ".join(texte.split())
    if len(texte) > longueur:
        texte = texte[:longueur].rsplit(" ", 1)[0].rstrip(".,;: ") + "…"
    return texte


def date_entree(entree) -> datetime | None:
    """Date de publication en UTC sans fuseau, None si absente."""
    t = entree.get("published_parsed") or entree.get("updated_parsed")
    return datetime.fromtimestamp(calendar.timegm(t), timezone.utc).replace(tzinfo=None) if t else None


def lire_sources() -> list[dict]:
    limite = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=AGE_MAX_JOURS)
    articles = []
    for src in SOURCES:
        try:
            flux = feedparser.parse(src["lien"], agent="Mozilla/5.0 NewsIA-veille")
        except Exception as e:
            log.warning(f"Veille : flux {src['source']} illisible : {e}")
            continue
        candidats = []
        for e in flux.entries:
            lien, titre, dt = e.get("link"), (e.get("title") or "").strip(), date_entree(e)
            if not lien or not lien.lower().startswith(("http://", "https://")) or not titre or not dt or dt < limite:
                continue
            description = e.get("summary") or e.get("description") or ""
            candidats.append({
                "url": lien, "titre": titre, "description": nettoyer_texte(description),
                "source": src["source"], "categorie": src["categorie"], "date": dt,
            })
        candidats.sort(key=lambda a: a["date"], reverse=True)
        articles += candidats[:PAR_SOURCE]
    return articles


def urls_connues(urls: list[str]) -> set[str]:
    if not urls:
        return set()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT url FROM veille_articles WHERE url = ANY(%s)", (urls,))
        return {r[0] for r in cursor.fetchall()}
    finally:
        cursor.close()
        conn.close()


def traduire(articles: list[dict]) -> list[dict]:
    """Traduit titre et description. Ne renvoie que les articles traduits : les autres seront retentés au prochain passage."""
    traduits_ok = []
    for debut in range(0, len(articles), LOT):
        lot = articles[debut:debut + LOT]
        entree = [{"i": i, "titre": a["titre"], "description": a["description"]} for i, a in enumerate(lot)]
        try:
            contenu, cout = appeler_chat({
                "model": MODEL,
                "reasoning_effort": "low",
                "verbosity": "low",
                "messages": [
                    {"role": "system", "content": INSTRUCTION},
                    {"role": "user", "content": json.dumps(entree, ensure_ascii=False)},
                ],
            })
            contenu = contenu.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            traduits = {int(t["i"]): t for t in json.loads(contenu)}
        except (requests.RequestException, ValueError, KeyError, TypeError) as e:
            log.warning(f"Veille : traduction impossible pour un lot de {len(lot)} articles : {e}")
            continue
        for i, a in enumerate(lot):
            t = traduits.get(i)
            if t and str(t.get("titre", "")).strip():
                a["titre"] = str(t["titre"]).strip()
                a["description"] = str(t.get("description", "")).strip()
                traduits_ok.append(a)
        log.info(f"Veille : {len(lot)} articles traduits, {cout:.4f} $")
    return traduits_ok


def enregistrer(articles: list[dict]) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        for a in articles:
            cursor.execute(
                """INSERT INTO veille_articles (url, titre, description, source, categorie, date_publication)
                   VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (url) DO NOTHING""",
                (a["url"], a["titre"], a["description"], a["source"], a["categorie"], a["date"]),
            )
        cursor.execute(
            "DELETE FROM veille_articles WHERE date_publication < (NOW() AT TIME ZONE 'UTC') - %s * INTERVAL '1 day'",
            (CONSERVATION_JOURS,),
        )
        conn.commit()
        return len(articles)
    except Exception as e:
        conn.rollback()
        log.error(f"[!] Erreur sauvegarde veille : {e}")
        return 0
    finally:
        cursor.close()
        conn.close()


def lancer() -> None:
    log.info("===== VEILLE TECH =====")
    creer_table()
    articles = lire_sources()
    connues = urls_connues([a["url"] for a in articles])
    nouveaux = [a for a in articles if a["url"] not in connues]
    log.info(f"Veille : {len(articles)} articles lus, {len(nouveaux)} nouveaux")
    if nouveaux:
        enregistrer(traduire(nouveaux))
    log.info("===== FIN VEILLE =====")


if __name__ == "__main__":
    lancer()
