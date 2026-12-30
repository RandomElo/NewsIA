import { beforeEach, vi } from "vitest";
import stockage from "./simules/async-storage.js";
import { reinitialiser } from "./simules/react-native.js";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const erreur = console.error;
console.error = (...args) => {
    if (!String(args[0]).includes("react-test-renderer is deprecated")) erreur(...args);
};

beforeEach(() => {
    stockage.vider();
    reinitialiser();
    // Aucun appel réseau réel : chaque test fournit son propre fetch
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("réseau interdit dans les tests"); }));
});
