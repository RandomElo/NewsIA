"""
Garde-fous communs : aucun .env lu, aucun appel réseau, aucune base autre que le
Postgres jetable de tests/lancer.sh (TEST_BDD_URL).
"""
import os
import socket
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import dotenv
import pytest

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE))

# Avant tout import des traitements : sinon load_dotenv() lirait le vrai .env du projet
dotenv.load_dotenv = lambda *a, **k: False
for variable in ("BDD_URL", "LITELLM_PROXY_URL", "LITELLM_API_KEY", "NTFY_TOPIC",
                 "DISCORD_WEBHOOK", "VEILLE_MODELE",
                 "BOURSE_API_URL", "BOURSE_API_KEY", "POSITIONS_SEUIL_PCT"):
    os.environ.pop(variable, None)

_connect = socket.socket.connect


@pytest.fixture(autouse=True)
def pas_de_reseau(monkeypatch):
    def connect_local(sock, adresse):
        if isinstance(adresse, tuple) and adresse[0] not in ("127.0.0.1", "::1", "localhost"):
            raise RuntimeError(f"Appel réseau interdit dans les tests : {adresse}")
        return _connect(sock, adresse)

    def resolution(hote, *a, **k):
        if hote not in ("127.0.0.1", "::1", "localhost", None):
            raise RuntimeError(f"Résolution DNS interdite dans les tests : {hote}")
        return _getaddrinfo(hote, *a, **k)

    _getaddrinfo = socket.getaddrinfo
    monkeypatch.setattr(socket.socket, "connect", connect_local)
    monkeypatch.setattr(socket, "getaddrinfo", resolution)


@pytest.fixture(autouse=True)
def periode_neuve():
    from traitements import periode
    periode._fin = None
    yield
    periode._fin = None


@pytest.fixture(autouse=True)
def etat_isole(monkeypatch, tmp_path):
    """État des traitements et verrou dans un dossier propre à chaque test."""
    from traitements import etat, verrou
    monkeypatch.setattr(etat, "DOSSIER_ETAT", tmp_path / "etat")
    monkeypatch.setattr(verrou, "CHEMIN", str(tmp_path / "verrou"))


# ── Base simulée ─────────────────────────────────────────────────────────────
class FauxCurseur:
    def __init__(self, base):
        self.base = base
        self.rowcount = 0
        self.description = [(c,) for c in base.colonnes]
        self.ferme = False

    def execute(self, sql, params=None):
        if self.base.erreur:
            raise self.base.erreur
        self.base.requetes.append((" ".join(sql.split()), params))
        self.rowcount = self.base.rowcount

    def executemany(self, sql, lignes):
        self.execute(sql, list(lignes))

    def fetchone(self):
        return self.base.unes.pop(0) if self.base.unes else None

    def fetchall(self):
        return self.base.lignes

    def close(self):
        self.ferme = True


class FausseBase:
    def __init__(self):
        self.requetes, self.lignes, self.unes, self.colonnes = [], [], [], []
        self.rowcount = 1
        self.erreur = None
        self.commits = self.rollbacks = self.fermetures = self.ouvertures = 0

    def connexion(self):
        self.ouvertures += 1
        return self

    def cursor(self):
        return FauxCurseur(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.fermetures += 1


@pytest.fixture
def fausse_base(monkeypatch):
    """Usage : base = fausse_base(module) remplace module.get_connection."""
    base = FausseBase()

    def brancher(*modules):
        for module in modules:
            monkeypatch.setattr(module, "get_connection", base.connexion)
        return base

    return brancher


# ── Postgres jetable ─────────────────────────────────────────────────────────
@pytest.fixture(scope="session")
def url_base_python():
    url = os.environ.get("TEST_BDD_URL")
    if not url:
        pytest.skip("TEST_BDD_URL absent : lancer tests/lancer.sh")
    import psycopg2
    admin = psycopg2.connect(url)
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute("DROP DATABASE IF EXISTS newsia_py WITH (FORCE)")
        cur.execute("CREATE DATABASE newsia_py")
    admin.close()
    return urlunsplit(urlsplit(url)._replace(path="/newsia_py"))


@pytest.fixture
def base_reelle(url_base_python, monkeypatch):
    """Base vierge ; renvoie une fonction sql(requete, params) -> lignes."""
    import psycopg2
    from traitements.bdd import connexion
    monkeypatch.setattr(connexion, "DB_URL", url_base_python)

    def sql(requete, params=None):
        conn = psycopg2.connect(url_base_python)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(requete, params)
                return cur.fetchall() if cur.description else []
        finally:
            conn.close()

    sql((RACINE / "tests" / "schema.sql").read_text(encoding="utf-8"))
    for migration in sorted((RACINE / "db" / "migrations").glob("*.sql")):
        sql(migration.read_text(encoding="utf-8"))
    return sql
