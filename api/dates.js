// Vrai pour une date du calendrier au format AAAA-MM-JJ (refuse 2026-13-45 ou 2026-02-30).
export function dateValide(date) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return false;
    const jour = new Date(`${date}T00:00:00.000Z`);
    return !Number.isNaN(jour.getTime()) && jour.toISOString().startsWith(date);
}

export function exigerDate(req, res, next) {
    if (!dateValide(req.params.date)) {
        return res.status(400).json({ error: "Date attendue au format AAAA-MM-JJ" });
    }
    next();
}
