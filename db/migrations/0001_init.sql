-- Schéma de News-IA. Sans effet sur une base où les tables existent déjà.
-- Toutes les migrations sont rejouables : les appliquer dans l'ordre, en entier.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS articles (
    id SERIAL PRIMARY KEY,
    titre TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    contenu TEXT,
    source TEXT,
    date_ajout TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
    embedding vector(1024),        -- voyage-4, titre + contenu
    embedding_titre vector(1024)   -- voyage-4, titre seul
);
CREATE TABLE IF NOT EXISTS clusters (
    id SERIAL PRIMARY KEY,
    topic_id INTEGER NOT NULL,
    titre TEXT NOT NULL,
    date_run TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
);
CREATE TABLE IF NOT EXISTS cluster_articles (
    cluster_id INTEGER NOT NULL REFERENCES clusters (id) ON DELETE CASCADE,
    article_id INTEGER NOT NULL REFERENCES articles (id) ON DELETE CASCADE,
    PRIMARY KEY (cluster_id, article_id)
);
CREATE TABLE IF NOT EXISTS resumes (
    id SERIAL PRIMARY KEY,
    cluster_id INTEGER NOT NULL,   -- sujet GPT ; -1 = ZoneBourse, 0 = bilan de la semaine
    cluster_id_fk INTEGER REFERENCES clusters (id) ON DELETE CASCADE,
    titre TEXT NOT NULL,
    resume TEXT NOT NULL,
    date_resume TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC'),
    prix DOUBLE PRECISION,
    nb_articles_rss INTEGER
);
CREATE TABLE IF NOT EXISTS collectes (
    id SERIAL PRIMARY KEY,
    date_collecte TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
    nb_articles_flux INTEGER NOT NULL,
    nb_nouveaux INTEGER NOT NULL
);
