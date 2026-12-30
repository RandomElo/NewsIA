-- Schéma de référence de la production, reconstruit d'après traitements/README.md (types TEXT,
-- vector(1024), index HNSW) et l'ancienne veille (colonne categorie, pas de statut).
-- Les migrations doivent s'appliquer dessus sans rien perdre. À remplacer par un export réel :
--   docker exec commun-postgres pg_dump -U <utilisateur> -d projets --schema-only \
--     -t articles -t clusters -t cluster_articles -t resumes -t collectes -t veille_articles
DROP SCHEMA public CASCADE;
CREATE SCHEMA public;
CREATE EXTENSION vector;

CREATE TABLE articles (
    id SERIAL PRIMARY KEY,
    titre TEXT,
    url TEXT UNIQUE,
    contenu TEXT,
    source TEXT,
    date_ajout TIMESTAMP DEFAULT now(),
    embedding vector(1024),
    embedding_titre vector(1024)
);
CREATE INDEX articles_embedding_idx ON articles USING hnsw (embedding vector_cosine_ops);
CREATE INDEX articles_source_idx ON articles (source);
CREATE INDEX articles_date_ajout_idx ON articles (date_ajout);
CREATE TABLE clusters (
    id SERIAL PRIMARY KEY,
    topic_id TEXT,
    titre TEXT,
    date_run TIMESTAMP DEFAULT now()
);
CREATE TABLE cluster_articles (
    cluster_id INTEGER REFERENCES clusters (id) ON DELETE CASCADE,
    article_id INTEGER REFERENCES articles (id) ON DELETE CASCADE,
    PRIMARY KEY (cluster_id, article_id)
);
CREATE TABLE resumes (
    id SERIAL PRIMARY KEY,
    cluster_id TEXT,
    titre TEXT,
    resume TEXT,
    cluster_id_fk INTEGER REFERENCES clusters (id),
    prix DOUBLE PRECISION,
    nb_articles_rss INTEGER,
    date_resume TIMESTAMP DEFAULT now()
);
CREATE TABLE collectes (
    id SERIAL PRIMARY KEY,
    date_collecte TIMESTAMP NOT NULL DEFAULT now(),
    nb_articles_flux INTEGER NOT NULL,
    nb_nouveaux INTEGER NOT NULL
);
CREATE INDEX collectes_date_collecte_idx ON collectes (date_collecte);
CREATE TABLE veille_articles (
    id SERIAL PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    titre TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    categorie TEXT NOT NULL,
    date_publication TIMESTAMP NOT NULL,
    date_ajout TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
);
