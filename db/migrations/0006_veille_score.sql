-- Intérêt noté par le tri de la veille (0 à 10) ; NULL = article retenu avant la notation.
ALTER TABLE veille_articles ADD COLUMN IF NOT EXISTS score SMALLINT;
