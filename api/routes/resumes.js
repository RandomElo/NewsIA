import { Router } from "express";
import { Op } from "sequelize";
import { Article, Resume, Cluster, ClusterArticle } from "../bdd/bdd.js";
import { exigerDate } from "../dates.js";
import { cache } from "../cache.js";

const router = Router();

// Résumés publiés une journée donnée (UTC), avec leurs articles sources
router.get("/:date", exigerDate, cache, async (req, res) => {
    const date = req.params.date;
    const start = new Date(date + "T00:00:00.000Z");
    const end = new Date(start.getTime() + 24 * 3600 * 1000);

    const resumes = await Resume.findAll({
        where: {
            date_resume: {
                [Op.gte]: start,
                [Op.lt]: end,
            },
        },
        order: [["date_resume", "DESC"]],
        attributes: ["titre", "resume", "date_resume", "cluster_id_fk", "prix", "nb_articles_rss"],
    });

    if (!resumes.length) return res.json({ date, nbArticlesRecuperes: null, resumes: [] });

    // Même valeur sur tous les résumés d'un run ; null pour les runs antérieurs à la colonne
    const nbArticlesRecuperes = resumes.find(r => r.nb_articles_rss != null)?.nb_articles_rss ?? null;

    // Récupérer tous les clusters en une seule requête
    const clusterIds = [...new Set(resumes.map(r => r.cluster_id_fk))];

    const [clusters, clustersArticles] = await Promise.all([
        Cluster.findAll({
            where: { id: { [Op.in]: clusterIds } },
            raw: true,
        }),
        ClusterArticle.findAll({
            where: { cluster_id: { [Op.in]: clusterIds } },
            raw: true,
        }),
    ]);

    // Récupérer tous les articles en une seule requête
    const articleIds = [...new Set(clustersArticles.map(ca => ca.article_id))];
    const articles = await Article.findAll({
        where: { id: { [Op.in]: articleIds } },
        attributes: ["id", "url", "titre"],
        raw: true,
    });

    // Construire des maps pour accès O(1)
    const clusterMap = new Map(clusters.map(c => [c.id, c]));
    const articleMap = new Map(articles.map(a => [a.id, a]));
    const clusterArticlesMap = clustersArticles.reduce((acc, ca) => {
        if (!acc.has(ca.cluster_id)) acc.set(ca.cluster_id, []);
        acc.get(ca.cluster_id).push(ca.article_id);
        return acc;
    }, new Map());

    // Construire le tableau de retour sans aucune requête supplémentaire
    const tableauRetour = resumes
        .filter(resume => clusterMap.has(resume.cluster_id_fk))
        .map(resume => {
            const articleIds = clusterArticlesMap.get(resume.cluster_id_fk) ?? [];
            const sources = articleIds
                .map(id => articleMap.get(id))
                .filter(Boolean) // le nettoyage du soir a pu supprimer un article
                .map(a => ({ lienArticle: a.url, nom: a.titre }));

            return { titre: resume.titre, resume: resume.resume, prix: resume.prix, sources };
        });

    res.json({ date, nbArticlesRecuperes, resumes: tableauRetour });
});

export default router;
