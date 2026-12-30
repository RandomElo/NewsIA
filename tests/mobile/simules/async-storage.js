import { vi } from "vitest";

const donnees = new Map();
export default {
    donnees,
    getItem: vi.fn(async (k) => donnees.get(k) ?? null),
    setItem: vi.fn(async (k, v) => { donnees.set(k, v); }),
    getAllKeys: vi.fn(async () => [...donnees.keys()]),
    multiRemove: vi.fn(async (cles) => cles.forEach((k) => donnees.delete(k))),
    vider() {
        donnees.clear();
        for (const f of [this.getItem, this.setItem, this.getAllKeys, this.multiRemove]) f.mockClear();
    },
};
