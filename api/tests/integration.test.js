// SQL réel sur un Postgres jetable (lancé par tests/lancer.sh), jamais sur la base de production.
import { describe, it, expect, vi, beforeAll, afterAll, beforeEach } from "vitest";
import { readFileSync, readdirSync } from "node:fs";
import pg from "pg";
import request from "supertest";
import { chargerApp } from "./aide.js";

vi.mock("dotenv", () => ({ default: { config: () => ({}) } }));
const URL_TEST = process.env.TEST_BDD_URL;

describe.skipIf(!URL_TEST)("API sur Postgres", () => {
    let app, client, bdd;
    beforeAll(async () => {
        // Base dédiée à l'API : les tests Python utilisent la leur
        const admin = new pg.Client({ connectionString: URL_TEST });
        await admin.connect();
        await admin.query("DROP DATABASE IF EXISTS newsia_api WITH (FORCE)");
        await admin.query("CREATE DATABASE newsia_api");
        await admin.end();
        const url = new URL(URL_TEST);
        url.pathname = "/newsia_api";
        client = new pg.Client({ connectionString: url.href });
        await client.connect();
        await client.query(readFileSync(new URL("../../tests/schema.sql", import.meta.url), "utf8"));
        const dossier = new URL("../../db/migrations/", import.meta.url);
        for (const fichier of readdirSync(dossier).sort()) {
            await client.query(readFileSync(new URL(fichier, dossier), "utf8"));
        }
        process.env.BDD_URL = url.href;
        process.env.PORT_EXPRESS = "0";
        vi.spyOn(console, "log").mockImplementation(() => {});
        ({ app } = await chargerApp());
        ({ bdd } = await import("../bdd/bdd.js"));
    }, 60_000); // premier CREATE DATABASE d'un Postgres neuf parfois lent
    afterAll(async () => {
        await bdd?.close();
        await client?.end();
    });
    beforeEach(async () => {
        await client.query("TRUNCATE articles, clusters, cluster_articles, resumes, collectes RESTART IDENTITY CASCADE");
        await client.query("DROP TABLE IF EXISTS veille_articles");
    });

    it("/veille renvoie une liste vide quand la table n'existe pas", async () => {
        const r = await request(app).get("/veille");
        expect(r.status).toBe(200);
        expect(r.body).toEqual({ articles: [] });
    });

    it("/veille garde les articles retenus depuis 7 jours, par jour de récupération puis par intérêt", async () => {
        await client.query(`CREATE TABLE veille_articles (id SERIAL, url TEXT UNIQUE, titre TEXT, description TEXT,
            source TEXT, statut TEXT, score SMALLINT, date_publication TIMESTAMP, date_ajout TIMESTAMP)`);
        await client.query(`INSERT INTO veille_articles (url, titre, description, source, statut, score, date_publication, date_ajout)
            SELECT url, titre, '', 's', statut, score, m - age, m - age
            FROM (SELECT date_trunc('day', NOW() AT TIME ZONE 'UTC') - INTERVAL '12 hours' AS m) j,
            (VALUES ('a', 'trop vieux', 'retenu', 10, INTERVAL '8 days'),
                    ('b', 'avant-veille', 'retenu', 10, INTERVAL '2 days'),
                    ('c', 'moyen', 'retenu', 7, INTERVAL '0'),
                    ('d', 'fort', 'retenu', 9, INTERVAL '1 hour'),
                    ('e', 'sans note', 'retenu', NULL, INTERVAL '0'),
                    ('f', 'écarté', 'ecarte', 9, INTERVAL '0'),
                    ('g', 'sans statut', NULL, 9, INTERVAL '0')) AS v(url, titre, statut, score, age)`);
        const r = await request(app).get("/veille");
        expect(r.body.articles.map(a => a.titre)).toEqual(["fort", "moyen", "sans note", "avant-veille"]);
        expect(r.body.articles[0].ajout).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
    });

    it("/collectes trie les passages par heure et cumule dans cet ordre", async () => {
        await client.query(`INSERT INTO collectes (date_collecte, nb_articles_flux, nb_nouveaux) VALUES
            ('2026-01-05 17:00:00', 30, 3), ('2026-01-05 02:00:00', 10, 1), ('2026-01-05 08:00:00', 20, 2)`);
        const r = await request(app).get("/collectes/2026-01-05");
        expect(r.body.collectes.map(c => [c.heure, c.nbArticlesFlux, c.cumul])).toEqual(
            [["03:00", 10, 1], ["09:00", 20, 3], ["18:00", 30, 6]]);
        expect(r.body.nbCollectes).toBe(3);
    });

    it("/collectes découpe la journée à l'heure de Paris (hiver, UTC+1)", async () => {
        await client.query(`INSERT INTO collectes (date_collecte, nb_articles_flux, nb_nouveaux) VALUES
            ('2026-01-04 22:59:00', 1, 100), ('2026-01-04 23:01:00', 2, 5), ('2026-01-05 22:01:00', 3, 7),
            ('2026-01-05 23:00:00', 4, 100)`);
        const r = await request(app).get("/collectes/2026-01-05");
        expect(r.body.collectes.map(c => c.heure)).toEqual(["00:01", "23:01"]);
        expect(r.body.nbArticlesRecuperes).toBe(12);
    });

    it("/collectes découpe la journée à l'heure de Paris (été, UTC+2)", async () => {
        await client.query(`INSERT INTO collectes (date_collecte, nb_articles_flux, nb_nouveaux) VALUES
            ('2026-07-04 21:59:00', 1, 100), ('2026-07-04 22:01:00', 2, 5), ('2026-07-05 22:00:00', 3, 100)`);
        const r = await request(app).get("/collectes/2026-07-05");
        expect(r.body.collectes.map(c => c.heure)).toEqual(["00:01"]);
    });

    it("/resumes renvoie les résumés du jour avec leurs sources", async () => {
        await client.query(`INSERT INTO articles (titre, url) VALUES ('A', 'https://a'), ('B', 'https://b');
            INSERT INTO clusters (topic_id, titre, date_run) VALUES (1, 'c1', NOW()), (2, 'c2', NOW());
            INSERT INTO cluster_articles VALUES (1, 1), (1, 2), (2, 2);
            INSERT INTO resumes (cluster_id, cluster_id_fk, titre, resume, date_resume, prix, nb_articles_rss) VALUES
                (1, 1, 'matin', 'r1', '2026-01-05 00:00:00', 0.5, 9),
                (2, 2, 'soir', 'r2', '2026-01-05 22:50:00', NULL, 9),
                (2, 2, 'lendemain', 'r3', '2026-01-06 00:00:00', 1, 9)`);
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.status).toBe(200);
        expect(r.body.nbArticlesRecuperes).toBe(9);
        expect(r.body.resumes.map(x => x.titre)).toEqual(["soir", "matin"]);
        expect(r.body.resumes[1]).toEqual({
            titre: "matin", resume: "r1", prix: 0.5,
            sources: expect.arrayContaining([{ lienArticle: "https://a", nom: "A" }, { lienArticle: "https://b", nom: "B" }]),
        });
    });

    it("BUG C2 : reste lisible après la purge d'un article", async () => {
        await client.query(`INSERT INTO clusters (topic_id, titre, date_run) VALUES (1, 'c1', NOW());
            INSERT INTO cluster_articles VALUES (1, 999);
            INSERT INTO resumes (cluster_id, cluster_id_fk, titre, resume, date_resume) VALUES (1, 1, 't', 'r', '2026-01-05 12:00')`);
        expect((await request(app).get("/resumes/2026-01-05")).status).toBe(200);
    });
});
