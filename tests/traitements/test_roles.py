"""Traitements et API sous les rôles Postgres restreints de db/roles.sql."""
from pathlib import Path
from urllib.parse import quote

import pytest

from test_integration import analyse_toleree, monde, verifier_publication  # noqa: F401 (fixtures)
from traitements import main, veille
from traitements.bdd import connexion

RACINE = Path(__file__).resolve().parents[2]
ROLES = RACINE / "db" / "roles.sql"
pytestmark = pytest.mark.xfail(not ROLES.exists(), reason="NI8 : pas encore de rôle restreint", strict=True)


@pytest.fixture
def sous_role(base_reelle, monkeypatch):
    """Crée la base avec un administrateur, puis fait tourner le code avec un rôle restreint."""
    admin_url = connexion.DB_URL
    # Table d'un autre projet de la base commune
    base_reelle("CREATE TABLE autre_projet (secret TEXT)")

    def prendre(role):
        base_reelle(ROLES.read_text(encoding="utf-8"))
        separateur = "&" if "?" in admin_url else "?"
        monkeypatch.setattr(connexion, "DB_URL", f"{admin_url}{separateur}options={quote('-c role=' + role)}")

        def sql(requete, params=None):
            conn = connexion.get_connection()
            try:
                with conn, conn.cursor() as cur:
                    cur.execute(requete, params)
                    return cur.fetchall() if cur.description else []
            finally:
                conn.close()

        return sql

    return prendre


def test_chaine_du_soir_sous_role_restreint(monde, analyse_toleree, sous_role):
    admin, notifications = monde
    sous_role("newsia_traitements")
    main.lancer()
    verifier_publication(admin, notifications)


def test_veille_sous_role_restreint(sous_role, monkeypatch):
    sql = sous_role("newsia_traitements")
    monkeypatch.setattr(veille, "lire_sources", lambda: [
        {"url": "https://v.example/a", "titre": "Titre", "description": "d", "source": "S",
         "date": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).replace(tzinfo=None)}])
    monkeypatch.setattr(veille, "trier", lambda a: (a, []))
    monkeypatch.setattr(veille, "resumer", lambda a: a)
    veille.lancer()
    assert sql("SELECT statut FROM veille_articles") == [("retenu",)]


@pytest.mark.parametrize("role,interdit", [
    ("newsia_api", "DELETE FROM resumes"), ("newsia_api", "INSERT INTO collectes VALUES (DEFAULT, now(), 1, 1)"),
    ("newsia_api", "SELECT * FROM autre_projet"), ("newsia_traitements", "SELECT * FROM autre_projet"),
    ("newsia_traitements", "CREATE TABLE intrus (x int)"), ("newsia_traitements", "DROP TABLE articles"),
])
def test_droits_refuses(sous_role, role, interdit):
    import psycopg2
    sql = sous_role(role)
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        sql(interdit)


def test_api_peut_lire(sous_role):
    sql = sous_role("newsia_api")
    for table in ("articles", "clusters", "cluster_articles", "resumes", "collectes", "veille_articles"):
        assert sql(f"SELECT count(*) FROM {table}") == [(0,)]
