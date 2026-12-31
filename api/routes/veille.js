import { Router } from "express";
import { QueryTypes } from "sequelize";
import { bdd } from "../bdd/bdd.js";
import { cache } from "../cache.js";

const router = Router();

// Veille technologique : articles récupérés depuis 7 jours (titre et résumé en français),
// par jour de récupération (heure de Paris) puis du plus intéressant au moins intéressant. Table remplie par traitements/veille.py.
router.get("/", cache, async (req, res, next) => {
    try {
        const articles = await bdd.query(
            `SELECT titre, description, url, source,
                    to_char(date_publication, 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS date,
                    to_char(date_ajout, 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS ajout
             FROM veille_articles
             WHERE statut = 'retenu' AND date_ajout >= (NOW() AT TIME ZONE 'UTC') - INTERVAL '7 days'
             ORDER BY (date_ajout AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Paris')::date DESC,
                      score DESC NULLS LAST, date_publication DESC`,
            { type: QueryTypes.SELECT },
        );
        res.json({ articles });
    } catch (e) {
        // Table ou colonne pas encore créée (veille pas encore lancée) : liste vide plutôt qu'une erreur
        if (["42P01", "42703"].includes(e.parent?.code)) return res.json({ articles: [] });
        next(e);
    }
});

export default router;
