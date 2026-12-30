import { Router } from "express";
import { QueryTypes } from "sequelize";
import { bdd } from "../bdd/bdd.js";
import { exigerDate } from "../dates.js";

const router = Router();

// Articles collectés au fil d'une journée (heure de Paris), une entrée par passage du cron.
// Lit la table collectes, qui n'est pas nettoyée le soir contrairement à articles.
router.get("/:date", exigerDate, async (req, res) => {
    const date = req.params.date;
    // date_collecte est stockée en UTC (timestamp sans fuseau) : on convertit les bornes
    // de la journée de Paris en UTC pour garder l'index utilisable
    const lignes = await bdd.query(
        `SELECT to_char(date_collecte AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Paris', 'HH24:MI') AS heure,
                nb_articles_flux, nb_nouveaux
         FROM collectes
         WHERE date_collecte >= (:date::date::timestamp AT TIME ZONE 'Europe/Paris') AT TIME ZONE 'UTC'
           AND date_collecte < ((:date::date + 1)::timestamp AT TIME ZONE 'Europe/Paris') AT TIME ZONE 'UTC'
         ORDER BY date_collecte`,
        { replacements: { date }, type: QueryTypes.SELECT },
    );

    let cumul = 0;
    const collectes = lignes.map(l => {
        cumul += l.nb_nouveaux;
        return { heure: l.heure, nbArticlesFlux: l.nb_articles_flux, nbNouveaux: l.nb_nouveaux, cumul };
    });

    res.json({ date, nbArticlesRecuperes: cumul, nbCollectes: collectes.length, collectes });
});

export default router;
