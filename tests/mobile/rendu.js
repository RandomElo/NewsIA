import React from "react";
import { act, create } from "react-test-renderer";

export async function monter(element) {
    let rendu;
    await act(async () => { rendu = create(element); });
    await attendre();
    return rendu;
}

export async function attendre(fois = 5) {
    for (let i = 0; i < fois; i++) {
        await act(async () => { await new Promise((r) => setImmediate(r)); });
    }
}

const chaine = (noeud) =>
    noeud == null ? "" : typeof noeud === "string" ? noeud
        : Array.isArray(noeud) ? noeud.map(chaine).join("") : chaine(noeud.children);

// Textes affichés, un par composant Text
export const textes = (rendu) =>
    rendu.root.findAll((n) => n.type === "Text").map((n) => chaine(n.children));

export function bouton(rendu, libelle) {
    const trouves = rendu.root.findAll((n) => n.type === "TouchableOpacity"
        && (n.props.accessibilityLabel === libelle
            || n.findAll((e) => e.type === "Text").some((e) => chaine(e.children) === libelle)));
    if (!trouves.length) throw new Error(`Bouton introuvable : ${libelle}`);
    return trouves[trouves.length - 1];
}

export async function appuyer(rendu, libelle) {
    await act(async () => { bouton(rendu, libelle).props.onPress(); });
    await attendre();
}

export const reponse = (corps, status = 200) => ({ ok: status < 400, status, json: async () => corps });
