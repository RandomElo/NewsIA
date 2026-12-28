// ============================================================
// ⚠️  À CONFIGURER  ⚠️
// Copie ce fichier en `config.js` (ignoré par git) et mets tes vraies adresses.
// ============================================================

// Adresse du serveur quand le téléphone est sur le WiFi de la maison (LAN)
export const LAN_URL = 'http://adresse-lan:8100';

// Adresse du serveur via Tailscale (téléphone en 4G / hors de la maison)
// Remplace XXX par l'IP Tailscale de ton serveur (ex: http://100.x.y.z:8100)
export const TAILSCALE_URL = 'http://adresse-tailscale:8100';

// Préfixe(s) d'IP locale considérés comme "réseau maison"
// (l'app regarde l'IP du téléphone : si elle commence par un de ces préfixes,
// on est sur le LAN, sinon on utilise l'adresse Tailscale)
export const LAN_IP_PREFIXES = ['192.168.X.'];

// Nombre de jours d'articles à garder en cache sur le téléphone (~1 mois)
export const CACHE_MAX_DAYS = 31;
