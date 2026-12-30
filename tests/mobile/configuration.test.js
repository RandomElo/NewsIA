import { describe, it, expect } from "vitest";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const lire = (f) => readFileSync(new URL(`../../mobile/${f}`, import.meta.url), "utf8");

describe("configuration de l'appli", () => {
    const app = JSON.parse(lire("app.json")).expo;

    it("garde le paquet Android (sinon l'appli installée n'est plus mise à jour)", () => {
        expect(app.android.package).toBe("fr.eloi.newsia");
        expect(app.name).toBe("News IA");
    });

    it("calcule une version et un versionCode croissant", () => {
        const { expo } = createRequire(import.meta.url)("../../mobile/app.config.js");
        expect(expo.version).toMatch(/^\d+\.\d+\.\d+$/);
        expect(expo.version.startsWith(app.version.split(".").slice(0, 2).join("."))).toBe(true);
        expect(expo.android.versionCode).toBeGreaterThan(400000);
        expect(expo.android.package).toBe(app.android.package);
    });

    it("charge la tâche de fond dès le point d'entrée", () => {
        expect(lire("index.js")).toContain("./src/utils/rappel");
    });

    it("le modèle de configuration exporte les mêmes noms que les tests", async () => {
        const exemple = await import("../../mobile/src/config.exemple.js");
        const simule = await import("./simules/config.js");
        expect(Object.keys(exemple).sort()).toEqual(Object.keys(simule).sort());
    });

    it("joint l'API par son nom .home, sans IP ni port", async () => {
        const exemple = await import("../../mobile/src/config.exemple.js");
        expect(exemple.API_URL).toBe("http://news.home");
    });

    it("n'autorise le HTTP en clair que vers .home en version publiée", () => {
        expect(app.plugins).toContain("./plugins/securite-reseau");
        expect(JSON.stringify(app.plugins)).not.toContain("usesCleartextTraffic");
        const { RELEASE } = createRequire(import.meta.url)("../../mobile/plugins/securite-reseau.js");
        expect(RELEASE).toContain('<base-config cleartextTrafficPermitted="false" />');
        expect(RELEASE.match(/<domain [^>]*>[^<]*<\/domain>/g)).toEqual(['<domain includeSubdomains="true">home</domain>']);
    });
});
