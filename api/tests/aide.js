import { vi } from "vitest";
import express from "express";

// serveur.js appelle app.listen à l'import : on intercepte la méthode sur le prototype
// d'Express (copiée sur chaque app à sa création) pour récupérer l'app sans ouvrir de port.
export async function chargerApp() {
    let app;
    const espion = vi.spyOn(express.application, "listen").mockImplementation(function () {
        app = this;
        return { close() {} };
    });
    await import("../serveur.js");
    const appels = [...espion.mock.calls];
    espion.mockRestore();
    return { app, appels };
}
