import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import * as Notifications from "./simules/notifications.js";
import { taches } from "./simules/task-manager.js";
import { registerTaskAsync } from "./simules/background-task.js";
import stockage from "./simules/async-storage.js";
import { majRappel, recalculerRappel, initialiserRappel } from "../../mobile/src/utils/rappel.js";
import { setLu } from "../../mobile/src/utils/lus.js";
import { reponse } from "./rendu.js";

const resumes = [{ titre: "A" }, { titre: "B" }];
const affichee = () => Notifications.scheduleNotificationAsync.mock.calls.at(-1)?.[0];
const etat = () => JSON.parse(stockage.donnees.get("rappel_edition"));

beforeEach(() => {
    Notifications.scheduleNotificationAsync.mockClear();
    Notifications.dismissNotificationAsync.mockClear();
});
afterEach(() => vi.useRealTimers());

describe("rappel de lecture", () => {
    it("affiche une notification persistante avec le nombre restant", async () => {
        await majRappel("2026-01-05", resumes);
        expect(etat()).toEqual({ date: "2026-01-05", titres: ["A", "B"] });
        expect(affichee()).toEqual({
            identifier: "rappel-lecture",
            content: expect.objectContaining({
                title: "2 résumés à lire", body: "Lundi 5 janvier 2026", sticky: true, autoDismiss: false,
            }),
            trigger: null,
        });
    });

    it("décompte les lus puis efface quand tout est lu", async () => {
        await setLu("2026-01-05", "A", true);
        await majRappel("2026-01-05", resumes);
        expect(affichee().content.title).toBe("1 résumé à lire");
        Notifications.scheduleNotificationAsync.mockClear();
        await setLu("2026-01-05", "B", true);
        await recalculerRappel();
        expect(affichee()).toBeUndefined();
        expect(Notifications.dismissNotificationAsync).toHaveBeenCalledWith("rappel-lecture");
    });

    it("ne revient pas à une édition plus ancienne", async () => {
        await majRappel("2026-01-05", resumes);
        await majRappel("2026-01-04", [{ titre: "Z" }]);
        expect(etat().date).toBe("2026-01-05");
    });

    it("efface quand aucune édition n'est connue", async () => {
        await recalculerRappel();
        expect(affichee()).toBeUndefined();
        expect(Notifications.dismissNotificationAsync).toHaveBeenCalled();
    });

    it("demande l'autorisation et programme la tâche de fond", async () => {
        await initialiserRappel();
        expect(Notifications.requestPermissionsAsync).toHaveBeenCalled();
        expect(registerTaskAsync).toHaveBeenCalledWith("rappel-lecture-fond", { minimumInterval: 15 });
    });

    it("la tâche de fond remonte jusqu'à la dernière édition", async () => {
        vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-01-11T10:00:00") });
        const demandees = [];
        fetch.mockImplementation(async (url, o) => {
            if (o.method === "HEAD") return reponse(null);
            demandees.push(url.split("/").at(-1));
            return reponse({ resumes: url.endsWith("2026-01-09") ? resumes : [] });
        });
        expect(await taches["rappel-lecture-fond"]()).toBe("succes");
        expect(demandees).toEqual(["2026-01-11", "2026-01-10", "2026-01-09"]);
        expect(etat().date).toBe("2026-01-09");
    });

    it("la tâche de fond s'arrête après 4 jours vides", async () => {
        fetch.mockImplementation(async () => reponse({ resumes: [] }));
        expect(await taches["rappel-lecture-fond"]()).toBe("succes");
        expect(fetch.mock.calls.filter(([, o]) => o.method === "GET")).toHaveLength(4);
    });

    it("la tâche de fond signale un serveur injoignable", async () => {
        expect(await taches["rappel-lecture-fond"]()).toBe("echec");
        expect(affichee()).toBeUndefined();
    });
});
