import { getJson } from './articles';

// Veille tech : { articles: [{ titre, description, url, source, date, ajout }] }
export async function fetchVeille() {
    const data = await getJson('/veille');
    if (!data || !Array.isArray(data.articles)) {
        throw new Error('Format de réponse invalide');
    }
    return data.articles;
}
