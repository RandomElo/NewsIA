-- Index utiles, créés seulement si aucun index ne commence déjà par la même colonne
-- (la base de production en a déjà certains sous d'autres noms).
DO $$
DECLARE
    voulu RECORD;
BEGIN
    FOR voulu IN
        SELECT * FROM (VALUES
            ('resumes', 'date_resume', 'btree', '(date_resume DESC)'),
            ('cluster_articles', 'cluster_id', 'btree', '(cluster_id)'),
            ('articles', 'date_ajout', 'btree', '(date_ajout)'),
            ('collectes', 'date_collecte', 'btree', '(date_collecte)'),
            ('veille_articles', 'date_publication', 'btree', '(date_publication DESC)'),
            ('articles', 'embedding', 'hnsw', '(embedding vector_cosine_ops)')
        ) AS v(nom_table, colonne, methode, definition)
    LOOP
        IF EXISTS (
            SELECT 1 FROM pg_index i
            JOIN pg_class c ON c.oid = i.indexrelid
            JOIN pg_am am ON am.oid = c.relam
            JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = i.indkey[0]
            WHERE i.indrelid = voulu.nom_table::regclass AND a.attname = voulu.colonne AND am.amname = voulu.methode
        ) THEN
            CONTINUE;
        END IF;
        -- Un index HNSW exige une dimension sur la colonne
        IF voulu.methode = 'hnsw' AND NOT EXISTS (
            SELECT 1 FROM pg_attribute WHERE attrelid = voulu.nom_table::regclass
              AND attname = voulu.colonne AND atttypmod > 0
        ) THEN
            CONTINUE;
        END IF;
        EXECUTE format('CREATE INDEX %I ON %I USING %s %s',
                       voulu.nom_table || '_' || voulu.colonne || '_idx', voulu.nom_table, voulu.methode,
                       voulu.definition);
    END LOOP;
END $$;
