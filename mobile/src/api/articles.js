import { getBaseUrl } from '../utils/network';

export async function getJson(chemin) {
    const baseUrl = await getBaseUrl();
    const url = `${baseUrl}${chemin}`;

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);

    try {
        const response = await fetch(url, {
            method: 'GET',
            headers: { Accept: 'application/json' },
            signal: controller.signal,
        });

        if (!response.ok) {
            throw new Error(`Erreur serveur : ${response.status}`);
        }

        return await response.json();
    } finally {
        clearTimeout(timeout);
    }
}

// Renvoie { nbArticlesRecuperes, resumes } pour une journée (AAAA-MM-JJ)
export async function fetchArticlesForDate(isoDate) {
    const json = await getJson(`/resumes/${encodeURIComponent(isoDate)}`);
    // Ancien format (avant le 07/10/2026) : la route renvoie directement le tableau
    const data = Array.isArray(json) ? { resumes: json } : json;

    if (!data || !Array.isArray(data.resumes)) {
        throw new Error('Format de réponse invalide');
    }

    return {
        nbArticlesRecuperes: data.nbArticlesRecuperes ?? null,
        resumes: data.resumes.map((resume) => ({
            titre: resume.titre,
            resume: resume.resume,
            prix: resume.prix ?? null,
            sources: resume.sources,
        })),
    };
}

// Suivi des collectes RSS d'une journée, avant la génération du soir
export async function fetchCollectesForDate(isoDate) {
    const data = await getJson(`/collectes/${encodeURIComponent(isoDate)}`);
    const collectes = Array.isArray(data.collectes) ? data.collectes : [];
    return {
        nbCollectes: data.nbCollectes ?? collectes.length,
        nbArticlesRecuperes: data.nbArticlesRecuperes ?? 0,
        derniereCollecte: collectes.length ? collectes[collectes.length - 1] : null,
    };
}

// Coût GPT total d'une journée, null si aucun prix n'est connu
export function coutTotal(resumes) {
    const prix = resumes.map((r) => r.prix).filter((p) => typeof p === 'number');
    return prix.length ? prix.reduce((total, p) => total + p, 0) : null;
}
