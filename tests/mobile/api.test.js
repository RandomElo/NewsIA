import { describe, it, expect, vi } from "vitest";
import { getJson, fetchArticlesForDate, fetchCollectesForDate, coutTotal } from "../../mobile/src/api/articles.js";
import { fetchVeille } from "../../mobile/src/api/veille.js";
import { reponse } from "./rendu.js";

// Le premier appel est le ping (HEAD), le second la requête
const servir = (corps, status) => fetch.mockImplementation(async (url, o) =>
    o.method === "HEAD" ? reponse(null) : reponse(corps, status));
const demandee = () => fetch.mock.calls.find(([, o]) => o.method === "GET")[0];

describe("getJson", () => {
    it("appelle le serveur et lit le JSON", async () => {
        servir({ a: 1 });
        expect(await getJson("/x")).toEqual({ a: 1 });
        expect(demandee()).toBe("http://lan.test:8100/x");
    });

    it("échoue sur une erreur HTTP", async () => {
        servir({}, 500);
        await expect(getJson("/x")).rejects.toThrow("Erreur serveur : 500");
    });

    it("abandonne après 5 s", async () => {
        vi.useFakeTimers();
        fetch.mockImplementation((_, o) => o.method === "HEAD" ? Promise.resolve(reponse(null))
            : new Promise((_, rejeter) => o.signal.addEventListener("abort", () => rejeter(new Error("abandon")))));
        const attente = expect(getJson("/x")).rejects.toThrow("abandon");
        await vi.advanceTimersByTimeAsync(5000);
        await attente;
        vi.useRealTimers();
    });
});

describe("résumés", () => {
    it("normalise la réponse", async () => {
        servir({ date: "d", nbArticlesRecuperes: 5, resumes: [{ titre: "T", resume: "R", sources: [], autre: 1 }] });
        expect(await fetchArticlesForDate("2026-01-05")).toEqual({
            nbArticlesRecuperes: 5, resumes: [{ titre: "T", resume: "R", prix: null, sources: [] }],
        });
        expect(demandee()).toBe("http://lan.test:8100/resumes/2026-01-05");
    });

    it("accepte l'ancien format tableau", async () => {
        servir([{ titre: "T", resume: "R", prix: 1, sources: [] }]);
        const r = await fetchArticlesForDate("2026-01-05");
        expect(r.nbArticlesRecuperes).toBeNull();
        expect(r.resumes[0].prix).toBe(1);
    });

    it.each([null, {}, { resumes: "x" }])("refuse le format %j", async (corps) => {
        servir(corps);
        await expect(fetchArticlesForDate("2026-01-05")).rejects.toThrow("Format de réponse invalide");
    });

    it("encode la date dans l'URL", async () => {
        servir({ resumes: [] });
        await fetchArticlesForDate("a/b?c");
        expect(demandee()).toBe("http://lan.test:8100/resumes/a%2Fb%3Fc");
    });
});

describe("collectes et veille", () => {
    it("résume la journée de collecte", async () => {
        servir({ nbCollectes: 2, nbArticlesRecuperes: 9, collectes: [{ heure: "00:01" }, { heure: "03:01" }] });
        expect(await fetchCollectesForDate("2026-01-05")).toEqual({
            nbCollectes: 2, nbArticlesRecuperes: 9, derniereCollecte: { heure: "03:01" },
        });
    });

    it("tolère une réponse vide", async () => {
        servir({});
        expect(await fetchCollectesForDate("2026-01-05")).toEqual({
            nbCollectes: 0, nbArticlesRecuperes: 0, derniereCollecte: null,
        });
    });

    it("renvoie les articles de veille", async () => {
        servir({ articles: [{ url: "https://a" }] });
        expect(await fetchVeille()).toEqual([{ url: "https://a" }]);
        expect(demandee()).toBe("http://lan.test:8100/veille");
    });

    it.each([{ articles: null }, { categories: [] }])("refuse une veille mal formée %j", async (corps) => {
        servir(corps);
        await expect(fetchVeille()).rejects.toThrow("Format de réponse invalide");
    });

    it("additionne les coûts connus", () => {
        expect(coutTotal([{ prix: 0.1 }, { prix: null }, { prix: 0.2 }])).toBeCloseTo(0.3);
        expect(coutTotal([{ prix: 0 }])).toBe(0);
        expect(coutTotal([{ prix: null }])).toBeNull();
        expect(coutTotal([])).toBeNull();
    });
});
