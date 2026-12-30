// tests/lancer.sh ne doit pas laisser passer une suite sans SQL réel.
import { describe, it, expect } from "vitest";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const lanceur = fileURLToPath(new URL("../../tests/lancer.sh", import.meta.url));

describe("tests/lancer.sh", () => {
    it("échoue si l'image Postgres manque", () => {
        const r = spawnSync("bash", [lanceur], {
            encoding: "utf8", timeout: 30_000,
            env: { ...process.env, IMAGE_POSTGRES: "newsia-image-absente:0" },
        });
        expect(r.status).toBeGreaterThan(0);
        expect(r.stdout).toContain("newsia-image-absente");
    });
});
