import AsyncStorage from '@react-native-async-storage/async-storage';
import { CACHE_MAX_DAYS } from '../config';
import { todayIso } from './dates';

const PREFIX = 'articles_';

export async function getCachedArticles(isoDate) {
  try {
    const raw = await AsyncStorage.getItem(PREFIX + isoDate);
    if (!raw) return null;
    const data = JSON.parse(raw);
    // Ancien format (avant le 07/10/2026) : simple tableau de résumés
    return Array.isArray(data) ? { nbArticlesRecuperes: null, resumes: data } : data;
  } catch (e) {
    return null;
  }
}

export async function setCachedArticles(isoDate, articles) {
  // Une journée vide n'est pas mise en cache : ses résumés peuvent arriver plus tard
  if (!articles.resumes.length) return;
  try {
    await AsyncStorage.setItem(PREFIX + isoDate, JSON.stringify(articles));
  } catch (e) {
    // stockage indisponible ou plein : on ignore silencieusement
  }
}

// Supprime du cache les jours plus vieux que CACHE_MAX_DAYS
export async function cleanOldCache() {
  try {
    const keys = await AsyncStorage.getAllKeys();
    const articleKeys = keys.filter((k) => k.startsWith(PREFIX));
    const today = new Date(`${todayIso()}T00:00:00`);

    const toRemove = articleKeys.filter((key) => {
      const isoDate = key.replace(PREFIX, '');
      const date = new Date(`${isoDate}T00:00:00`);
      const diffDays = (today - date) / (1000 * 60 * 60 * 24);
      return diffDays > CACHE_MAX_DAYS;
    });

    if (toRemove.length) {
      await AsyncStorage.multiRemove(toRemove);
    }
  } catch (e) {
    // ignore
  }
}
