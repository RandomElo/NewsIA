import { getJson } from './articles';

// Veille tech : { categories: [{ id, nom, nbArticles, articles: [{ titre, description, url, source, date }] }] }
export async function fetchVeille() {
    const data = await getJson('/veille');
    if (!data || !Array.isArray(data.categories)) {
        throw new Error('Format de réponse invalide');
    }
    return data.categories;
}
