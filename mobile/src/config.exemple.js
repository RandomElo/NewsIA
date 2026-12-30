// Copie ce fichier en `config.js` (ignoré par git).

// Adresse de l'API : un nom .home, servi par Caddy sur la Raspberry. Il fonctionne à la maison
// comme dehors (Tailscale). Jamais d'IP ni de port ; http n'est autorisé que vers .home.
export const API_URL = 'http://news.home';

// Nombre de jours d'articles à garder en cache sur le téléphone (~1 mois)
export const CACHE_MAX_DAYS = 31;
