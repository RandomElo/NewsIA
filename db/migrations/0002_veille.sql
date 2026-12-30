-- Veille tech : créée auparavant par traitements/veille.py à chaque passage.
CREATE TABLE IF NOT EXISTS veille_articles (
    id SERIAL PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    titre TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    date_publication TIMESTAMP NOT NULL,
    date_ajout TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC')
);
-- statut : 'retenu' (affiché) ou 'ecarte' ; NULL = ancien article sans résumé, à repasser au tri
ALTER TABLE veille_articles ADD COLUMN IF NOT EXISTS statut TEXT;
ALTER TABLE veille_articles DROP COLUMN IF EXISTS categorie;
