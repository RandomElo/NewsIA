-- Un rôle par service sur la base partagée (à exécuter par un administrateur, après les migrations).
-- Rejouable. Aucun mot de passe ici : ensuite, dans psql,
--   ALTER ROLE newsia_api LOGIN;          \password newsia_api
--   ALTER ROLE newsia_traitements LOGIN;  \password newsia_traitements
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'newsia_api') THEN
        CREATE ROLE newsia_api NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'newsia_traitements') THEN
        CREATE ROLE newsia_traitements NOLOGIN;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO newsia_api, newsia_traitements;

-- API : lecture seule
GRANT SELECT ON articles, clusters, cluster_articles, resumes, collectes, veille_articles TO newsia_api;

-- Traitements : leurs tables seulement, sans pouvoir en créer ni en modifier la structure
GRANT SELECT, INSERT, UPDATE, DELETE
    ON articles, clusters, cluster_articles, resumes, collectes, veille_articles TO newsia_traitements;
GRANT USAGE, SELECT
    ON SEQUENCE articles_id_seq, clusters_id_seq, resumes_id_seq, collectes_id_seq, veille_articles_id_seq
    TO newsia_traitements;
