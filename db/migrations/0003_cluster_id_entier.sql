-- Aligne les colonnes texte sur les modèles (INTEGER). Rien à faire si elles sont déjà entières.
-- 'zonebourse-force' devient -1. Toute autre valeur non numérique arrête la migration sans rien
-- modifier : la corriger à la main, puis relancer.
DO $$
DECLARE
    cible RECORD;
    inconnues TEXT;
BEGIN
    FOR cible IN
        SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND (table_name, column_name) IN (('resumes', 'cluster_id'), ('clusters', 'topic_id'))
          AND data_type IN ('text', 'character varying', 'character')
    LOOP
        EXECUTE format(
            'SELECT string_agg(DISTINCT quote_literal(%I), '', '') FROM %I '
            'WHERE %I <> ''zonebourse-force'' AND %I !~ ''^-?[0-9]{1,9}$''',
            cible.column_name, cible.table_name, cible.column_name, cible.column_name) INTO inconnues;
        IF inconnues IS NOT NULL THEN
            RAISE EXCEPTION 'Migration arrêtée : %.% contient des valeurs non numériques : %',
                cible.table_name, cible.column_name, left(inconnues, 500);
        END IF;
        EXECUTE format(
            'ALTER TABLE %I ALTER COLUMN %I TYPE integer USING CASE '
            'WHEN %I = ''zonebourse-force'' THEN -1 ELSE %I::integer END',
            cible.table_name, cible.column_name, cible.column_name, cible.column_name);
    END LOOP;
END $$;
