// Toute erreur non traitée : détail dans les journaux, message générique pour le client.
export function erreurs(err, req, res, next) {
    console.error(err);
    res.removeHeader("Cache-Control");
    if (res.headersSent) return next(err);
    const statut = err.status >= 400 && err.status < 500 ? err.status : 500;
    res.status(statut).json({ error: statut === 500 ? "Erreur interne" : "Requête invalide" });
}
