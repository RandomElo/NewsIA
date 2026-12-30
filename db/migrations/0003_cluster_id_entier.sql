-- Aligne les colonnes texte sur les modèles (INTEGER). Rien à faire si elles sont déjà entières.
-- 'zonebourse-force' devient -1 ; toute autre valeur non numérique devient -2.
DO $$
DECLARE
    cible RECORD;
BEGIN
    FOR cible IN
        SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND (table_name, column_name) IN (('resumes', 'cluster_id'), ('clusters', 'topic_id'))
          AND data_type IN ('text', 'character varying', 'character')
    LOOP
        EXECUTE format(
            'ALTER TABLE %I ALTER COLUMN %I TYPE integer USING CASE '
            'WHEN %I = ''zonebourse-force'' THEN -1 WHEN %I ~ ''^-?[0-9]{1,9}$'' THEN %I::integer '
            'WHEN %I IS NULL THEN NULL ELSE -2 END',
            cible.table_name, cible.column_name, cible.column_name, cible.column_name,
            cible.column_name, cible.column_name);
    END LOOP;
END $$;
