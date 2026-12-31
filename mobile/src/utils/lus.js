import AsyncStorage from '@react-native-async-storage/async-storage';
import { todayIso } from './dates';
import { CACHE_MAX_DAYS } from '../config';

const PREFIX = 'lus_';

// Titres des résumés déjà lus pour une journée (AAAA-MM-JJ)
export async function getLus(isoDate) {
    try {
        const raw = await AsyncStorage.getItem(PREFIX + isoDate);
        const liste = raw ? JSON.parse(raw) : [];
        return Array.isArray(liste) ? liste : [];
    } catch (e) {
        return [];
    }
}

// Les écritures se suivent : plusieurs résumés peuvent être lus au même instant
let file = Promise.resolve();

export function setLu(isoDate, titre, lu) {
    const ecriture = file.then(async () => {
        const lus = await getLus(isoDate);
        const suivant = lu ? [...new Set([...lus, titre])] : lus.filter((t) => t !== titre);
        try {
            await AsyncStorage.setItem(PREFIX + isoDate, JSON.stringify(suivant));
        } catch (e) {
            // stockage indisponible : on ignore
        }
        return suivant;
    });
    file = ecriture.catch(() => {});
    return ecriture;
}

// Supprime l'état « lu » des jours sortis du cache
export async function cleanOldLus() {
    try {
        const keys = (await AsyncStorage.getAllKeys()).filter((k) => k.startsWith(PREFIX));
        const today = new Date(`${todayIso()}T00:00:00`);
        const anciens = keys.filter((k) => {
            const jours = (today - new Date(`${k.slice(PREFIX.length)}T00:00:00`)) / 86400000;
            return jours > CACHE_MAX_DAYS;
        });
        if (anciens.length) await AsyncStorage.multiRemove(anciens);
    } catch (e) {
        // ignore
    }
}
