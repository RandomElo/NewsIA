// 5 minutes de cache navigateur. Retiré en cas d'erreur (voir erreurs.js).
export function cache(req, res, next) {
    res.set("Cache-Control", "public, max-age=300");
    next();
}
