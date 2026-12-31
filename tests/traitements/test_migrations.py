"""db/migrations sur une base vide et sur le schéma de référence de la production (pgvector réel)."""
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
MIGRATIONS = sorted((RACINE / "db" / "migrations").glob("*.sql"))
TABLES = {"articles", "clusters", "cluster_articles", "resumes", "collectes", "veille_articles"}


def migrer(sql):
    assert MIGRATIONS, "aucune migration"
    for fichier in MIGRATIONS:
        sql(fichier.read_text(encoding="utf-8"))


def type_de(sql, table, colonne):
    return sql("SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
               "WHERE attrelid = %s::regclass AND attname = %s AND NOT attisdropped", (table, colonne))


def index_de(sql):
    return " ".join(r[0] for r in sql("SELECT indexdef FROM pg_indexes WHERE schemaname = 'public'"))


def verifier_schema(sql):
    assert TABLES <= {r[0] for r in sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    assert type_de(sql, "resumes", "cluster_id") == [("integer",)]
    assert type_de(sql, "clusters", "topic_id") == [("integer",)]
    assert type_de(sql, "articles", "embedding") == [("vector(1024)",)]
    assert type_de(sql, "veille_articles", "statut") == [("text",)]
    assert type_de(sql, "veille_articles", "categorie") == []
    assert type_de(sql, "veille_articles", "score") == [("smallint",)]
    index = index_de(sql)
    for attendu in ("USING hnsw (embedding vector_cosine_ops)", "resumes USING btree (date_resume",
                    "cluster_articles USING btree (cluster_id", "articles USING btree (date_ajout",
                    "collectes USING btree (date_collecte", "veille_articles USING btree (date_publication"):
        assert attendu in index, attendu


@pytest.fixture
def base(base_reelle):
    base_reelle("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    return base_reelle


def test_base_vide_puis_rejouable(base):
    migrer(base)
    migrer(base)
    verifier_schema(base)


@pytest.mark.parametrize("types", ["texte", "entiers"])
def test_schema_existant_conserve_les_donnees(base, types):
    base((RACINE / "tests" / "schema_reference.sql").read_text(encoding="utf-8"))
    if types == "entiers":
        base("ALTER TABLE resumes ALTER cluster_id TYPE integer USING 0; "
             "ALTER TABLE clusters ALTER topic_id TYPE integer USING 0")
        base("INSERT INTO resumes (cluster_id, titre, resume) VALUES (3, 'a', 'r'), (-1, 'zb', 'r'), (0, 'bilan', 'r')")
    else:
        base("INSERT INTO resumes (cluster_id, titre, resume) VALUES "
             "('3', 'a', 'r'), ('zonebourse-force', 'zb', 'r'), ('0', 'bilan', 'r')")
        base("INSERT INTO clusters (topic_id, titre) VALUES ('zonebourse-force', 'zb'), ('2', 'c')")
    base("INSERT INTO veille_articles (url, titre, source, categorie, date_publication) "
         "VALUES ('u', 't', 's', 'ia', NOW())")
    migrer(base)
    migrer(base)
    verifier_schema(base)
    assert base("SELECT titre, cluster_id FROM resumes ORDER BY titre") == [("a", 3), ("bilan", 0), ("zb", -1)]
    assert base("SELECT url, statut FROM veille_articles") == [("u", None)]
    if types == "texte":
        assert base("SELECT topic_id FROM clusters ORDER BY topic_id") == [(-1,), (2,)]


def test_valeur_inconnue_arrete_sans_rien_perdre(base):
    import psycopg2
    base((RACINE / "tests" / "schema_reference.sql").read_text(encoding="utf-8"))
    base("INSERT INTO resumes (cluster_id, titre, resume) VALUES ('3', 'a', 'r'), ('t-inconnu', 'b', 'r')")
    with pytest.raises(psycopg2.errors.RaiseException, match="t-inconnu"):
        migrer(base)
    assert type_de(base, "resumes", "cluster_id") == [("text",)]
    assert base("SELECT cluster_id FROM resumes ORDER BY titre") == [("3",), ("t-inconnu",)]


def test_colonne_embedding_titre_ajoutee_a_une_base_existante(base):
    base((RACINE / "tests" / "schema_reference.sql").read_text(encoding="utf-8"))
    base("ALTER TABLE articles DROP COLUMN embedding_titre")
    migrer(base)
    migrer(base)
    assert type_de(base, "articles", "embedding_titre") == [("vector(1024)",)]
