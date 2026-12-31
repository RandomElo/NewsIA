// Format utilisé par le calendrier, le cache et l'API : "AAAA-MM-JJ"

export function toIso(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function todayIso() {
  return toIso(new Date());
}

// Les résumés sont générés à 23 h 50 : la dernière édition complète est celle de la veille
export function yesterdayIso() {
  const date = new Date();
  date.setDate(date.getDate() - 1);
  return toIso(date);
}

// Décale une date AAAA-MM-JJ de n jours
export function decalerIso(isoDate, jours) {
  const date = new Date(`${isoDate}T00:00:00`);
  date.setDate(date.getDate() + jours);
  return toIso(date);
}

export function formatDisplayDate(isoDate) {
  const date = new Date(`${isoDate}T00:00:00`);
  const formatted = date.toLocaleDateString('fr-FR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
  return formatted.charAt(0).toUpperCase() + formatted.slice(1);
}

export function formatPrix(prix) {
  return `${prix.toLocaleString('fr-FR', { maximumFractionDigits: 4 })} $`;
}
