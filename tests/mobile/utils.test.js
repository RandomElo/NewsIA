import { describe, it, expect, vi, afterEach } from "vitest";
import stockage from "./simules/async-storage.js";
import { todayIso, yesterdayIso, decalerIso, formatDisplayDate, formatPrix } from "../../mobile/src/utils/dates.js";
import { getCachedArticles, setCachedArticles, cleanOldCache } from "../../mobile/src/utils/cache.js";
import { getLus, setLu, cleanOldLus } from "../../mobile/src/utils/lus.js";
import { getBaseUrl } from "../../mobile/src/utils/network.js";

afterEach(() => vi.useRealTimers());
const maintenant = (iso) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });

describe("dates", () => {
    it("utilise la date locale, pas UTC", () => {
        maintenant("2026-01-15T23:30:00Z"); // 00:30 à Paris le 16
        expect(todayIso()).toBe("2026-01-16");
        expect(yesterdayIso()).toBe("2026-01-15");
    });

    it.each([
        ["2026-01-01", -1, "2025-12-31"],
        ["2026-02-28", 1, "2026-03-01"],
        ["2026-03-29", 1, "2026-03-30"],
        ["2026-10-25", -1, "2026-10-24"],
        ["2028-02-28", 1, "2028-02-29"],
        ["2026-05-05", 0, "2026-05-05"],
    ])("decalerIso(%s, %i) = %s", (date, n, attendu) => {
        expect(decalerIso(date, n)).toBe(attendu);
    });

    it("affiche la date en français avec une majuscule", () => {
        expect(formatDisplayDate("2026-01-05")).toBe("Lundi 5 janvier 2026");
    });

    it("affiche le prix à la française", () => {
        expect(formatPrix(0.123456)).toBe("0,1235 $");
        expect(formatPrix(0)).toBe("0 $");
    });
});

const jour = { nbArticlesRecuperes: 3, resumes: [{ titre: "A" }] };

describe("cache des résumés", () => {
    it("aller-retour", async () => {
        await setCachedArticles("2026-01-05", jour);
        expect(stockage.donnees.has("articles_2026-01-05")).toBe(true);
        expect(await getCachedArticles("2026-01-05")).toEqual(jour);
    });

    it("ne met pas en cache une journée vide", async () => {
        await setCachedArticles("2026-01-05", { resumes: [] });
        expect(stockage.donnees.size).toBe(0);
    });

    it("lit l'ancien format", async () => {
        stockage.donnees.set("articles_2026-01-05", '[{"titre":"A"}]');
        expect(await getCachedArticles("2026-01-05")).toEqual({ nbArticlesRecuperes: null, resumes: [{ titre: "A" }] });
    });

    it("renvoie null si absent, illisible ou stockage en panne", async () => {
        expect(await getCachedArticles("2026-01-05")).toBeNull();
        stockage.donnees.set("articles_2026-01-05", "{cassé");
        expect(await getCachedArticles("2026-01-05")).toBeNull();
        stockage.setItem.mockRejectedValueOnce(new Error("plein"));
        await expect(setCachedArticles("2026-01-06", jour)).resolves.toBeUndefined();
    });

    it("purge après 31 jours sans toucher aux autres clés", async () => {
        maintenant("2026-03-01T12:00:00");
        for (const cle of ["articles_2026-03-01", "articles_2026-01-29", "articles_2026-01-28", "lus_2000-01-01"]) {
            stockage.donnees.set(cle, "x");
        }
        await cleanOldCache();
        expect([...stockage.donnees.keys()]).toEqual(["articles_2026-03-01", "articles_2026-01-29", "lus_2000-01-01"]);
    });
});

describe("résumés lus", () => {
    it("coche et décoche sans doublon", async () => {
        expect(await setLu("2026-01-05", "A", true)).toEqual(["A"]);
        expect(await setLu("2026-01-05", "A", true)).toEqual(["A"]);
        await setLu("2026-01-05", "B", true);
        expect(await setLu("2026-01-05", "A", false)).toEqual(["B"]);
        expect(await getLus("2026-01-05")).toEqual(["B"]);
        expect(await getLus("2026-01-06")).toEqual([]);
    });

    it.each(["{cassé", '{"a":1}'])("tolère une valeur invalide %s", async (valeur) => {
        stockage.donnees.set("lus_2026-01-05", valeur);
        expect(await getLus("2026-01-05")).toEqual([]);
    });

    it("purge après 31 jours", async () => {
        maintenant("2026-03-01T12:00:00");
        stockage.donnees.set("lus_2026-02-28", "[]").set("lus_2026-01-01", "[]").set("articles_2000-01-01", "[]");
        await cleanOldLus();
        expect([...stockage.donnees.keys()]).toEqual(["lus_2026-02-28", "articles_2000-01-01"]);
    });
});

// NI4 remplacera les deux adresses par un nom .home : ces tests devront suivre
describe("adresse du serveur", () => {
    it.each([[200, "lan"], [404, "lan"], [500, "tailscale"]])("réponse %i du LAN -> %s", async (status, hote) => {
        fetch.mockResolvedValue({ ok: status < 400, status });
        expect(await getBaseUrl()).toBe(`http://${hote}.test:8100`);
        expect(fetch).toHaveBeenCalledWith("http://lan.test:8100", expect.objectContaining({ method: "HEAD" }));
    });

    it("bascule sur Tailscale si le LAN ne répond pas", async () => {
        expect(await getBaseUrl()).toBe("http://tailscale.test:8100");
    });

    it("abandonne le LAN après 1,5 s", async () => {
        vi.useFakeTimers();
        fetch.mockImplementation((_, { signal }) => new Promise((_, rejeter) =>
            signal.addEventListener("abort", () => rejeter(new Error("abandon")))));
        const promesse = getBaseUrl();
        await vi.advanceTimersByTimeAsync(1500);
        expect(await promesse).toBe("http://tailscale.test:8100");
    });
});
