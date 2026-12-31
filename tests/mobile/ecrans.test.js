import React from "react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act } from "react-test-renderer";
import { Linking, defilement, emettreEtat } from "./simules/react-native.js";
import * as Clipboard from "./simules/clipboard.js";
import stockage from "./simules/async-storage.js";
import ArticleCard from "../../mobile/src/components/ArticleCard.js";
import HomeScreen from "../../mobile/src/screens/HomeScreen.js";
import VeilleScreen from "../../mobile/src/screens/VeilleScreen.js";
import App from "../../mobile/App.js";
import { DELAI_LECTURE } from "../../mobile/src/utils/lecture.js";
import { monter, attendre, textes, appuyer, bouton, reponse } from "./rendu.js";

const AUJOURDHUI = "2026-01-15";
const HIER = "2026-01-14";
let serveur;

beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(`${AUJOURDHUI}T10:00:00`) });
    vi.spyOn(console, "warn").mockImplementation(() => {});
    serveur = {
        resumes: {
            [HIER]: {
                nbArticlesRecuperes: 120,
                resumes: [
                    { titre: "Premier", resume: "Texte 1", prix: 0.01, sources: [{ nom: "Source A", lienArticle: "https://a.example" }] },
                    { titre: "Second", resume: "Texte 2", prix: 0.02, sources: [] },
                ],
            },
        },
        collectes: { nbCollectes: 2, nbArticlesRecuperes: 30, collectes: [{ heure: "09:01", nbArticlesFlux: 44 }] },
        veille: {
            articles: [
                { titre: "Modèle", description: "Résumé du modèle", url: "https://v.example", source: "Src", date: "2026-01-14T07:00:00Z", ajout: "2026-01-14T18:00:00Z" },
                { titre: "Faille", description: "Résumé de la faille", url: "https://f.example", source: "CERT", date: "2026-01-13T07:00:00Z", ajout: "2026-01-13T18:00:00Z" },
            ],
        },
        panne: false,
    };
    fetch.mockImplementation(async (url, o) => {
        if (serveur.panne) throw new Error("hors ligne");
        if (o.method === "HEAD") return reponse(null);
        const [, route, date] = new URL(url).pathname.split("/");
        if (route === "veille") return reponse(serveur.veille);
        if (route === "collectes") return reponse(serveur.collectes);
        return reponse(serveur.resumes[date] ?? { resumes: [] });
    });
});
afterEach(() => vi.useRealTimers());

const appels = (route) => fetch.mock.calls.filter(([u, o]) => o.method === "GET" && u.includes(route)).map(([u]) => u);

describe("carte d'article", () => {
    const article = {
        titre: "Titre", resume: "Résumé",
        sources: [{ nom: "Source A", lienArticle: "https://a.example" }, { nom: "Sans lien" }],
    };

    it("affiche titre, résumé et nombre de sources", async () => {
        const r = await monter(<ArticleCard article={article} />);
        expect(textes(r)).toEqual(expect.arrayContaining(["Titre", "Résumé", "Voir les 2 sources"]));
        expect(textes(r)).not.toContain("Marquer lu");
        expect(textes(r)).not.toContain("Source A");
    });

    it("ouvre la liste des sources puis un lien", async () => {
        const r = await monter(<ArticleCard article={article} />);
        await appuyer(r, "Voir les 2 sources");
        expect(textes(r)).toEqual(expect.arrayContaining(["Sources (2)", "Source A", "https://a.example", "Sans lien"]));
        await appuyer(r, "Source A");
        expect(Linking.openURL).toHaveBeenCalledWith("https://a.example");
        expect(() => bouton(r, "Sans lien")).not.toThrow(); // le fond de la modale
    });

    it("copie le résumé", async () => {
        const r = await monter(<ArticleCard article={article} />);
        await act(async () => { r.root.findAll((n) => n.type === "TouchableOpacity")[0].props.onPress(); });
        expect(Clipboard.setStringAsync).toHaveBeenCalledWith("Résumé");
    });

    it("se marque lu à la copie ou à l'ouverture des sources, sans bouton à cocher", async () => {
        const lu = vi.fn();
        const r = await monter(<ArticleCard article={article} onLu={lu} />);
        expect(textes(r)).not.toContain("Lu");
        await act(async () => { r.root.findAll((n) => n.type === "TouchableOpacity")[0].props.onPress(); });
        await appuyer(r, "Voir les 2 sources");
        expect(lu).toHaveBeenCalledTimes(2);
        await act(async () => { r.update(<ArticleCard article={article} lu onLu={lu} />); });
        expect(textes(r)).toContain("Lu");
    });

    it("sans source, pas de bouton", async () => {
        const r = await monter(<ArticleCard article={{ titre: "T", resume: "R", sources: [] }} />);
        expect(textes(r).join()).not.toContain("source");
    });

    it("BUG V6 : n'ouvre pas un lien qui n'est pas http(s)", async () => {
        const piege = { ...article, sources: [{ nom: "Piège", lienArticle: "intent://x" }] };
        const r = await monter(<ArticleCard article={piege} />);
        await appuyer(r, "Voir les 1 sources");
        await appuyer(r, "Piège");
        expect(Linking.openURL).not.toHaveBeenCalled();
    });
});

describe("écran Actus", () => {
    it("ouvre sur la dernière édition avec ses statistiques", async () => {
        const r = await monter(<HomeScreen />);
        const t = textes(r);
        expect(t).toContain("Mercredi 14 janvier 2026");
        expect(t).toContain("2 résumés · 0 lu · 120 articles collectés · Coût : 0,03 $");
        expect(t).toEqual(expect.arrayContaining(["Premier", "Texte 1", "Second", "Sommaire", "1.", "2."]));
        expect(t).not.toContain("Dernière édition");
    });

    it("mémorise le jour et affiche le cache hors ligne", async () => {
        await monter(<HomeScreen />);
        expect(stockage.donnees.has(`articles_${HIER}`)).toBe(true);
        serveur.panne = true;
        const r = await monter(<HomeScreen />);
        expect(textes(r)).toEqual(expect.arrayContaining(["Hors-ligne : affichage de la version en cache", "Premier"]));
    });

    it("signale un serveur injoignable sans cache", async () => {
        serveur.panne = true;
        const r = await monter(<HomeScreen />);
        expect(textes(r)).toEqual(expect.arrayContaining(["Impossible de joindre le serveur.", "Aucun résumé pour cette date."]));
    });

    it("change de jour avec les flèches, et suit les collectes du jour", async () => {
        const r = await monter(<HomeScreen />);
        await appuyer(r, "Jour suivant");
        const t = textes(r);
        expect(t).toContain("Jeudi 15 janvier 2026");
        expect(t).toContain("Les résumés du jour sont générés à 23 h 50.");
        expect(t).toContain("2 passes · 30 articles récupérés au total\nDernière à 09:01 : 44 articles lus dans les flux");
        expect(bouton(r, "Jour suivant").props.disabled).toBe(true);
        await appuyer(r, "Dernière édition");
        expect(textes(r)).toContain("Premier");
    });

    it("sert un jour ancien depuis le cache sans rappeler le serveur", async () => {
        stockage.donnees.set("articles_2026-01-13", JSON.stringify({ resumes: [{ titre: "Ancien", resume: "x", sources: [] }] }));
        const r = await monter(<HomeScreen />);
        await appuyer(r, "Jour précédent");
        expect(textes(r)).toContain("Ancien");
        expect(appels("/resumes/2026-01-13")).toEqual([]);
    });

    it("choisit un jour dans le calendrier", async () => {
        const r = await monter(<HomeScreen />);
        await appuyer(r, "Calendrier");
        const calendrier = r.root.find((n) => n.type === "Calendar");
        expect(calendrier.props.maxDate).toBe(AUJOURDHUI);
        await act(async () => { calendrier.props.onDayPress({ dateString: "2026-01-02" }); });
        await attendre();
        expect(textes(r)).toContain("Vendredi 2 janvier 2026");
        expect(r.root.findAll((n) => n.type === "Calendar")).toHaveLength(0);
    });

    const afficher = async (r, titres, regle = 0) => {
        const liste = r.root.find((n) => n.type === "FlatList");
        await act(async () => {
            liste.props.viewabilityConfigCallbackPairs[regle].onViewableItemsChanged({ viewableItems: titres.map((titre) => ({ item: { titre } })) });
        });
    };
    const patienter = async (ms) => {
        await act(async () => { vi.advanceTimersByTime(ms); });
        await attendre();
    };
    const minuteursSimules = () => vi.useFakeTimers({
        toFake: ["Date", "setTimeout", "clearTimeout"], now: new Date(`${AUJOURDHUI}T10:00:00`),
    });
    const lusMemorises = () => JSON.parse(stockage.donnees.get(`lus_${HIER}`) ?? "[]");

    it("marque comme lus les résumés restés à l'écran, sans en perdre", async () => {
        minuteursSimules();
        const r = await monter(<HomeScreen />);
        await afficher(r, ["Premier"]);
        await afficher(r, ["Second"], 1); // carte haute : seconde règle
        await patienter(DELAI_LECTURE - 1);
        expect(lusMemorises()).toEqual([]);
        await patienter(1);
        expect(lusMemorises()).toEqual(["Premier", "Second"]);
        expect(textes(r).some((x) => x.includes("2 lus"))).toBe(true);
    });

    it("ignore un résumé qui ne fait que passer, l'onglet masqué et l'appli en arrière-plan", async () => {
        minuteursSimules();
        const r = await monter(<HomeScreen />);
        await afficher(r, ["Premier"]);
        await patienter(DELAI_LECTURE / 2);
        await afficher(r, ["Second"]);
        await patienter(DELAI_LECTURE / 2);
        expect(lusMemorises()).toEqual([]);
        await act(async () => { emettreEtat("background"); });
        await patienter(DELAI_LECTURE);
        expect(lusMemorises()).toEqual([]);
        await act(async () => { r.update(<HomeScreen actif={false} />); });
        await act(async () => { emettreEtat("active"); });
        await attendre();
        await afficher(r, ["Second"]);
        await patienter(DELAI_LECTURE);
        expect(lusMemorises()).toEqual([]);
    });

    it("défile depuis le sommaire", async () => {
        const r = await monter(<HomeScreen />);
        await appuyer(r, "Sommaire");
        expect(defilement.scrollToEnd).toHaveBeenCalled();
        const entrees = r.root.findAll((n) => n.type === "TouchableOpacity"
            && n.findAll((e) => e.type === "Text" && [e.props.children].flat().join("") === "2.").length);
        await act(async () => { entrees[0].props.onPress(); });
        expect(defilement.scrollToIndex).toHaveBeenCalledWith({ index: 1, viewOffset: 8 });
    });

    it("recharge au tirer-pour-rafraîchir", async () => {
        const r = await monter(<HomeScreen />);
        const avant = appels(`/resumes/${HIER}`).length;
        const liste = r.root.find((n) => n.type === "FlatList");
        await act(async () => { liste.props.refreshControl.props.onRefresh(); });
        await attendre();
        expect(appels(`/resumes/${HIER}`)).toHaveLength(avant + 1);
    });

    it("passe à la nouvelle édition quand l'appli revient le lendemain", async () => {
        const r = await monter(<HomeScreen />);
        vi.setSystemTime(new Date("2026-01-16T08:00:00"));
        await act(async () => { emettreEtat("active"); });
        await attendre();
        expect(textes(r)).toContain("Jeudi 15 janvier 2026");
    });
});

describe("écran Veille", () => {
    it("liste tous les articles avec leur résumé, dans l'ordre reçu, et ouvre le lien", async () => {
        const r = await monter(<VeilleScreen />);
        const t = textes(r);
        expect(t).toEqual(expect.arrayContaining(["Veille tech", "Modèle", "Résumé du modèle", "Src", "Mercredi 14 janvier 2026",
            "Faille", "Résumé de la faille", "CERT", "Mardi 13 janvier 2026"]));
        expect(t.join()).not.toContain("14/01/2026");
        expect(t.indexOf("Modèle")).toBeLessThan(t.indexOf("Faille"));
        await appuyer(r, "Modèle");
        expect(Linking.openURL).toHaveBeenCalledWith("https://v.example");
    });

    it.each(["javascript:alert(1)", "intent://x", "file:///etc", ""])("n'ouvre pas le lien %j", async (url) => {
        serveur.veille.articles[0].url = url;
        const r = await monter(<VeilleScreen />);
        await appuyer(r, "Modèle");
        expect(Linking.openURL).not.toHaveBeenCalled();
    });

    it("affiche le cache hors ligne", async () => {
        await monter(<VeilleScreen />);
        serveur.panne = true;
        const r = await monter(<VeilleScreen />);
        expect(textes(r)).toEqual(expect.arrayContaining(["Hors-ligne : affichage de la version en cache", "Modèle"]));
    });

    it("signale l'absence de serveur et de cache", async () => {
        serveur.panne = true;
        const r = await monter(<VeilleScreen />);
        expect(textes(r)).toContain("Impossible de joindre le serveur.");
        expect(textes(r)).not.toContain("Aucun article de veille pour le moment.");
    });

    it("annonce une veille vide", async () => {
        serveur.veille = { articles: [] };
        const r = await monter(<VeilleScreen />);
        expect(textes(r)).toContain("Aucun article de veille pour le moment.");
    });
});

describe("navigation", () => {
    it("deux onglets, les deux écrans restent montés", async () => {
        const r = await monter(<App />);
        expect(textes(r)).toEqual(expect.arrayContaining(["Actus", "Veille tech", "Premier", "Modèle"]));
        const masques = () => r.root.findAll((n) => n.type === "View" && [n.props.style].flat().some((s) => s?.display === "none"));
        expect(masques()).toHaveLength(1);
        await appuyer(r, "Veille tech");
        expect(masques()).toHaveLength(1);
        expect(textes(r)).toContain("Premier");
    });
});
