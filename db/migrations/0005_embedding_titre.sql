-- La base de production date d'avant cette colonne (écrite par clustering/hdbscan.py) :
-- 0001 ne crée que les tables absentes, pas les colonnes manquantes.
ALTER TABLE articles ADD COLUMN IF NOT EXISTS embedding_titre vector(1024);
