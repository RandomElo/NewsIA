import { describe, it, expect, vi, beforeAll, beforeEach } from "vitest";
import request from "supertest";
import { Op, QueryTypes } from "sequelize";
import { chargerApp } from "./aide.js";

const faux = vi.hoisted(() => ({
    bdd: { query: null },
    Article: { findAll: null },
    Resume: { findAll: null },
    Cluster: { findAll: null },
    ClusterArticle: { findAll: null },
}));
vi.mock("dotenv", () => ({ default: { config: () => ({}) } }));
vi.mock("../bdd/bdd.js", () => faux);

let app, appels;
beforeAll(async () => {
    process.env.PORT_EXPRESS = "8100";
    ({ app, appels } = await chargerApp());
});
beforeEach(() => {
    faux.bdd.query = vi.fn().mockResolvedValue([]);
    faux.Article.findAll = vi.fn().mockResolvedValue([]);
    faux.Resume.findAll = vi.fn().mockResolvedValue([]);
    faux.Cluster.findAll = vi.fn().mockResolvedValue([]);
    faux.ClusterArticle.findAll = vi.fn().mockResolvedValue([]);
});

const resume = (extra = {}) => ({
    titre: "Titre", resume: "Texte", date_resume: new Date("2026-01-05T22:50:00Z"),
    cluster_id_fk: 1, prix: 0.01, nb_articles_rss: 120, ...extra,
});

function jeuComplet() {
    faux.Resume.findAll.mockResolvedValue([resume(), resume({ titre: "Deux", cluster_id_fk: 2, prix: null })]);
    faux.Cluster.findAll.mockResolvedValue([{ id: 1 }, { id: 2 }]);
    faux.ClusterArticle.findAll.mockResolvedValue([
        { cluster_id: 1, article_id: 10 },
        { cluster_id: 1, article_id: 11 },
        { cluster_id: 2, article_id: 10 },
    ]);
    faux.Article.findAll.mockResolvedValue([
        { id: 10, url: "https://a.example/10", titre: "Source A" },
        { id: 11, url: "https://a.example/11", titre: "Source B" },
    ]);
}

describe("démarrage", () => {
    it("écoute sur PORT_EXPRESS", () => {
        expect(appels).toHaveLength(1);
        expect(appels[0][0]).toBe("8100");
    });
});

describe("GET /resumes/:date", () => {
    it("renvoie une réponse vide quand aucun résumé, sans autre requête", async () => {
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.status).toBe(200);
        expect(r.body).toEqual({ date: "2026-01-05", nbArticlesRecuperes: null, resumes: [] });
        expect(faux.Cluster.findAll).not.toHaveBeenCalled();
    });

    it("interroge la journée UTC entière, du plus récent au plus ancien", async () => {
        await request(app).get("/resumes/2026-01-05");
        const [options] = faux.Resume.findAll.mock.calls[0];
        expect(options.where.date_resume[Op.gte].toISOString()).toBe("2026-01-05T00:00:00.000Z");
        // Borne haute : 23:59:59.999 aujourd'hui, minuit suivant après la correction m2
        expect(["2026-01-05T23:59:59.999Z", "2026-01-06T00:00:00.000Z"])
            .toContain(options.where.date_resume[Op.lt].toISOString());
        expect(options.order).toEqual([["date_resume", "DESC"]]);
    });

    it("assemble résumés et sources, avec exactement ces clés", async () => {
        jeuComplet();
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.status).toBe(200);
        expect(r.body).toEqual({
            date: "2026-01-05",
            nbArticlesRecuperes: 120,
            resumes: [
                {
                    titre: "Titre", resume: "Texte", prix: 0.01,
                    sources: [
                        { lienArticle: "https://a.example/10", nom: "Source A" },
                        { lienArticle: "https://a.example/11", nom: "Source B" },
                    ],
                },
                { titre: "Deux", resume: "Texte", prix: null, sources: [{ lienArticle: "https://a.example/10", nom: "Source A" }] },
            ],
        });
    });

    it("fait une seule requête par table, avec des ids dédoublonnés", async () => {
        jeuComplet();
        await request(app).get("/resumes/2026-01-05");
        expect(faux.Cluster.findAll).toHaveBeenCalledTimes(1);
        expect(faux.ClusterArticle.findAll).toHaveBeenCalledTimes(1);
        expect(faux.Article.findAll).toHaveBeenCalledTimes(1);
        expect(faux.Article.findAll.mock.calls[0][0].where.id[Op.in]).toEqual([10, 11]);
    });

    it("prend le premier nb_articles_rss renseigné, sinon null", async () => {
        faux.Resume.findAll.mockResolvedValue([resume({ nb_articles_rss: null }), resume({ nb_articles_rss: 42 })]);
        expect((await request(app).get("/resumes/2026-01-05")).body.nbArticlesRecuperes).toBe(42);
        faux.Resume.findAll.mockResolvedValue([resume({ nb_articles_rss: null })]);
        expect((await request(app).get("/resumes/2026-01-05")).body.nbArticlesRecuperes).toBeNull();
    });

    it("conserve nb_articles_rss = 0", async () => {
        faux.Resume.findAll.mockResolvedValue([resume({ nb_articles_rss: 0 })]);
        expect((await request(app).get("/resumes/2026-01-05")).body.nbArticlesRecuperes).toBe(0);
    });

    it("écarte un résumé dont le cluster n'existe plus", async () => {
        jeuComplet();
        faux.Cluster.findAll.mockResolvedValue([{ id: 2 }]);
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.body.resumes.map(x => x.titre)).toEqual(["Deux"]);
    });

    it("renvoie des sources vides pour un cluster sans article (bilan hebdo)", async () => {
        faux.Resume.findAll.mockResolvedValue([resume()]);
        faux.Cluster.findAll.mockResolvedValue([{ id: 1 }]);
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.body.resumes[0].sources).toEqual([]);
    });

    it("renvoie 500 avec un champ error si la base échoue", async () => {
        faux.Resume.findAll.mockRejectedValue(new Error("panne"));
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.status).toBe(500);
        expect(typeof r.body.error).toBe("string");
    });

    // Anti-régression
    it("BUG C2 : ignore une source dont l'article a été purgé au lieu de renvoyer 500", async () => {
        jeuComplet();
        faux.Article.findAll.mockResolvedValue([{ id: 10, url: "https://a.example/10", titre: "Source A" }]);
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.status).toBe(200);
        expect(r.body.resumes[0].sources).toEqual([{ lienArticle: "https://a.example/10", nom: "Source A" }]);
    });

    it("BUG m2 : renvoie 400 sur une date invalide", async () => {
        faux.Resume.findAll.mockRejectedValue(new Error("Invalid date"));
        expect((await request(app).get("/resumes/abc")).status).toBe(400);
    });

    it("BUG m1 : ne renvoie pas le message d'erreur interne", async () => {
        faux.Resume.findAll.mockRejectedValue(new Error("relation secrete_interne"));
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.body.error).not.toContain("secrete_interne");
    });
});

describe("GET /collectes/:date", () => {
    it.each(["abc", "2026-1-5", "20260105", "2026-01-05x", "2026-01-05%27%20OR%201=1"])(
        "refuse la date %s en 400 sans toucher la base", async (date) => {
            const r = await request(app).get(`/collectes/${date}`);
            expect(r.status).toBe(400);
            expect(r.body).toEqual({ error: "Date attendue au format AAAA-MM-JJ" });
            expect(faux.bdd.query).not.toHaveBeenCalled();
        });

    it("passe la date en paramètre lié, en requête SELECT", async () => {
        await request(app).get("/collectes/2026-01-05");
        const [sql, options] = faux.bdd.query.mock.calls[0];
        expect(options).toEqual({ replacements: { date: "2026-01-05" }, type: QueryTypes.SELECT });
        expect(sql).not.toContain("2026-01-05");
        expect(sql).toContain("Europe/Paris");
    });

    it("cumule les nouveaux articles au fil de la journée", async () => {
        faux.bdd.query.mockResolvedValue([
            { heure: "00:01", nb_articles_flux: 50, nb_nouveaux: 30 },
            { heure: "03:01", nb_articles_flux: 60, nb_nouveaux: 0 },
            { heure: "06:01", nb_articles_flux: 70, nb_nouveaux: 12 },
        ]);
        const r = await request(app).get("/collectes/2026-01-05");
        expect(r.body).toEqual({
            date: "2026-01-05",
            nbArticlesRecuperes: 42,
            nbCollectes: 3,
            collectes: [
                { heure: "00:01", nbArticlesFlux: 50, nbNouveaux: 30, cumul: 30 },
                { heure: "03:01", nbArticlesFlux: 60, nbNouveaux: 0, cumul: 30 },
                { heure: "06:01", nbArticlesFlux: 70, nbNouveaux: 12, cumul: 42 },
            ],
        });
    });

    it("renvoie zéro sans collecte", async () => {
        const r = await request(app).get("/collectes/2026-01-05");
        expect(r.body).toEqual({ date: "2026-01-05", nbArticlesRecuperes: 0, nbCollectes: 0, collectes: [] });
    });

    it("renvoie 500 si la base échoue", async () => {
        faux.bdd.query.mockRejectedValue(new Error("panne"));
        const r = await request(app).get("/collectes/2026-01-05");
        expect(r.status).toBe(500);
        expect(typeof r.body.error).toBe("string");
    });
});

describe("GET /veille", () => {
    const ligne = (n) => ({ titre: `T${n}`, description: `R${n}`, url: `https://v.example/${n}`, source: "S",
        date: "2026-01-05T07:00:00Z" });

    it("renvoie une liste unique, dans l'ordre de la base, avec les résumés", async () => {
        faux.bdd.query.mockResolvedValue([ligne(2), ligne(1)]);
        const r = await request(app).get("/veille");
        expect(r.status).toBe(200);
        expect(r.body).toEqual({ articles: [ligne(2), ligne(1)] });
    });

    it("se limite aux articles récupérés depuis 7 jours, par jour de récupération puis par intérêt", async () => {
        await request(app).get("/veille");
        const sql = faux.bdd.query.mock.calls[0][0];
        expect(sql).toContain("statut = 'retenu'");
        expect(sql).toContain("INTERVAL '7 days'");
        expect(sql).toContain("date_ajout >=");
        expect(sql).toContain("score DESC NULLS LAST");
    });

    it.each(["42P01", "42703"])("renvoie une liste vide si la table ou la colonne manque (%s)", async (code) => {
        faux.bdd.query.mockRejectedValue(Object.assign(new Error("absente"), { parent: { code } }));
        const r = await request(app).get("/veille");
        expect(r.status).toBe(200);
        expect(r.body).toEqual({ articles: [] });
    });

    it("renvoie 500 pour les autres erreurs SQL", async () => {
        faux.bdd.query.mockRejectedValue(Object.assign(new Error("autre"), { parent: { code: "42501" } }));
        expect((await request(app).get("/veille")).status).toBe(500);
    });
});

describe("surface HTTP", () => {
    it("renvoie 404 sur une route inconnue", async () => {
        expect((await request(app).get("/")).status).toBe(404);
        expect((await request(app).get("/resumes")).status).toBe(404);
    });

    it("n'accepte pas les écritures", async () => {
        expect((await request(app).post("/veille")).status).toBe(404);
        expect((await request(app).delete("/resumes/2026-01-05")).status).toBe(404);
    });

    it("répond au HEAD (ping de l'appli mobile)", async () => {
        expect((await request(app).head("/veille")).status).toBe(200);
    });
});

describe("durcissement", () => {
    it("retire x-powered-by et pose nosniff", async () => {
        const r = await request(app).get("/veille");
        expect(r.headers["x-powered-by"]).toBeUndefined();
        expect(r.headers["x-content-type-options"]).toBe("nosniff");
        expect(r.headers["strict-transport-security"]).toBeUndefined();
    });

    it.each(["/veille", "/resumes/2026-01-05"])("met %s en cache 5 minutes", async (chemin) => {
        expect((await request(app).get(chemin)).headers["cache-control"]).toBe("public, max-age=300");
    });

    it("ne met pas une erreur en cache", async () => {
        faux.Resume.findAll.mockRejectedValue(new Error("panne"));
        const r = await request(app).get("/resumes/2026-01-05");
        expect(r.status).toBe(500);
        expect(r.headers["cache-control"]).toBeUndefined();
    });

    it("compresse les grosses réponses", async () => {
        faux.bdd.query.mockResolvedValue(Array.from({ length: 50 }, () => ({ description: "x".repeat(100) })));
        const r = await request(app).get("/veille").set("Accept-Encoding", "gzip");
        expect(r.headers["content-encoding"]).toBe("gzip");
    });

    it.each(["/resumes/2026-13-45", "/resumes/2026-02-30", "/collectes/2026-13-45", "/resumes/abc"])(
        "refuse %s en 400 sans toucher la base", async (chemin) => {
            expect((await request(app).get(chemin)).status).toBe(400);
            expect(faux.Resume.findAll).not.toHaveBeenCalled();
            expect(faux.bdd.query).not.toHaveBeenCalled();
        });

    it("cache le message interne sur les trois routes", async () => {
        const panne = new Error("relation secrete_interne");
        faux.Resume.findAll.mockRejectedValue(panne);
        faux.bdd.query.mockRejectedValue(panne);
        for (const chemin of ["/resumes/2026-01-05", "/collectes/2026-01-05", "/veille"]) {
            const r = await request(app).get(chemin);
            expect([r.status, r.body]).toEqual([500, { error: "Erreur interne" }]);
        }
    });

    it("compte la limite par appareil annoncé par Caddy, sans croire le reste de l'en-tête", async () => {
        const restant = async (xff) => Number(
            /r=(\d+)/.exec((await request(app).get("/").set("X-Forwarded-For", xff)).headers.ratelimit)[1]);
        const premier = await restant("192.168.1.50");
        expect(await restant("1.2.3.4, 192.168.1.50")).toBe(premier - 1);
        expect(await restant("192.168.1.51")).toBe(premier);
    });

    // En dernier : le compteur est partagé par tous les tests du fichier
    it("limite le nombre de requêtes par minute", async () => {
        let statut = 200;
        for (let i = 0; i < 400 && statut !== 429; i++) statut = (await request(app).get("/")).status;
        expect(statut).toBe(429);
    });
});
