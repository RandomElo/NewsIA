import { LAN_URL, TAILSCALE_URL } from '../config';

// Tente de joindre le serveur local avec un timeout rapide
async function pingServer(url, timeoutMs = 1500) {
    const controller = new AbortController();
    const id = setTimeout(() => controller.abort(), timeoutMs);

    try {
        // Envoie une simple requête HEAD (ou GET) vers le serveur
        const response = await fetch(url, { method: 'HEAD', signal: controller.signal });
        clearTimeout(id);
        return response.ok || response.status < 500;
    } catch (e) {
        return false;
    }
}

export async function getBaseUrl() {
    // 1. On teste d'abord si le serveur local répond (1.5s max)
    const isLocalReachable = await pingServer(LAN_URL, 1500);

    if (isLocalReachable) {
        return LAN_URL;
    }

    // 2. Sinon, on bascule sur Tailscale
    return TAILSCALE_URL;
}