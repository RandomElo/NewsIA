import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Notifications from 'expo-notifications';
import * as TaskManager from 'expo-task-manager';
import * as BackgroundTask from 'expo-background-task';
import { fetchArticlesForDate } from '../api/articles';
import { getLus } from './lus';
import { todayIso, decalerIso, formatDisplayDate } from './dates';

// Notification persistante « N résumés à lire » : elle reste tant que l'édition la plus récente
// n'est pas lue en entier, puis disparaît. Mise à jour par l'appli ouverte et par une tâche de fond.

const ID = 'rappel-lecture';
const CANAL = 'rappel';
const TACHE = 'rappel-lecture-fond';
const ETAT = 'rappel_edition'; // { date, titres } de l'édition la plus récente connue
const JOURS_RECHERCHE = 4;     // week-end : l'édition du vendredi reste la plus récente

Notifications.setNotificationHandler({
    handleNotification: async () => ({
        shouldShowBanner: false,
        shouldShowList: true,
        shouldPlaySound: false,
        shouldSetBadge: false,
    }),
});

async function lireEtat() {
    try {
        const raw = await AsyncStorage.getItem(ETAT);
        return raw ? JSON.parse(raw) : null;
    } catch (e) {
        return null;
    }
}

// Le canal doit exister avant la demande de permission (Android 13+)
async function creerCanal() {
    await Notifications.setNotificationChannelAsync(CANAL, {
        name: 'Rappel de lecture',
        importance: Notifications.AndroidImportance.LOW,
        showBadge: false,
    });
}

async function afficher(restants, date) {
    await creerCanal();
    await Notifications.scheduleNotificationAsync({
        identifier: ID,
        content: {
            title: `${restants} résumé${restants > 1 ? 's' : ''} à lire`,
            body: formatDisplayDate(date),
            sticky: true,
            autoDismiss: false,
            channelId: CANAL,
        },
        trigger: null,
    });
}

async function effacer() {
    await Notifications.dismissNotificationAsync(ID).catch(() => {});
    await Notifications.cancelScheduledNotificationAsync(ID).catch(() => {});
}

// Recalcule le nombre de résumés non lus de l'édition connue et met la notification à jour
export async function recalculerRappel() {
    try {
        const etat = await lireEtat();
        if (!etat || !etat.titres.length) return effacer();
        const lus = await getLus(etat.date);
        const restants = etat.titres.filter((t) => !lus.includes(t)).length;
        if (restants > 0) await afficher(restants, etat.date);
        else await effacer();
    } catch (e) {
        console.warn('Rappel de lecture :', e);
    }
}

// Enregistre l'édition affichée si elle est au moins aussi récente que celle connue
export async function majRappel(date, resumes) {
    try {
        const etat = await lireEtat();
        if (etat && etat.date > date) return;
        await AsyncStorage.setItem(ETAT, JSON.stringify({ date, titres: resumes.map((r) => r.titre) }));
    } catch (e) {
        // stockage indisponible : on tente quand même le recalcul
    }
    await recalculerRappel();
}

// Demande l'autorisation de notifier (Android 13+) et programme la tâche de fond
export async function initialiserRappel() {
    try {
        await creerCanal();
        await Notifications.requestPermissionsAsync();
        await BackgroundTask.registerTaskAsync(TACHE, { minimumInterval: 15 });
    } catch (e) {
        console.warn('Rappel de lecture : initialisation impossible', e);
    }
}

// Tâche de fond : cherche la dernière édition sur le serveur, puis recalcule
TaskManager.defineTask(TACHE, async () => {
    try {
        const aujourdhui = todayIso();
        for (let i = 0; i < JOURS_RECHERCHE; i++) {
            const date = decalerIso(aujourdhui, -i);
            const { resumes } = await fetchArticlesForDate(date);
            if (resumes.length) {
                await majRappel(date, resumes);
                return BackgroundTask.BackgroundTaskResult.Success;
            }
        }
        return BackgroundTask.BackgroundTaskResult.Success;
    } catch (e) {
        // serveur injoignable : on garde la notification telle quelle
        return BackgroundTask.BackgroundTaskResult.Failed;
    }
});
