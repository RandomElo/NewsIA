-- Schéma de test reconstruit à partir des modèles Sequelize et des requêtes SQL
-- (le vrai schéma de production n'est pas dans le dépôt), avec la vraie extension pgvector.
-- Les colonnes vector n'ont pas de dimension ici pour accepter les petits vecteurs des tests ;
-- la dimension 1024 et l'index HNSW sont vérifiés par test_migrations.py.
DROP SCHEMA public CASCADE;
CREATE SCHEMA public;
CREATE EXTENSION vector;

CREATE TABLE articles (
    id SERIAL PRIMARY KEY,
    titre TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    contenu TEXT,
    source TEXT,
    embedding vector,
    embedding_titre vector,
    date_ajout TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC')
);
CREATE TABLE clusters (
    id SERIAL PRIMARY KEY,
    topic_id INTEGER NOT NULL,
    titre TEXT NOT NULL,
    date_run TIMESTAMP NOT NULL
);
CREATE TABLE cluster_articles (
    cluster_id INTEGER NOT NULL REFERENCES clusters (id) ON DELETE CASCADE,
    article_id INTEGER NOT NULL,
    PRIMARY KEY (cluster_id, article_id)
);
CREATE TABLE resumes (
    id SERIAL PRIMARY KEY,
    cluster_id INTEGER NOT NULL,
    cluster_id_fk INTEGER REFERENCES clusters (id) ON DELETE CASCADE,
    titre TEXT NOT NULL,
    resume TEXT NOT NULL,
    date_resume TIMESTAMP DEFAULT (NOW() AT TIME ZONE 'UTC'),
    prix DOUBLE PRECISION,
    nb_articles_rss INTEGER
);
CREATE TABLE collectes (
    id SERIAL PRIMARY KEY,
    date_collecte TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
    nb_articles_flux INTEGER NOT NULL,
    nb_nouveaux INTEGER NOT NULL
);
