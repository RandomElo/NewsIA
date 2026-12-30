import { describe, it, expect, vi } from "vitest";

vi.mock("dotenv", () => ({ default: { config: () => ({}) } }));
// Aucune connexion n'est ouverte : Sequelize ne se connecte qu'à la première requête
process.env.BDD_URL = "postgres://test@127.0.0.1:1/test";
vi.spyOn(console, "log").mockImplementation(() => {});
const { Article, Cluster, ClusterArticle, Resume } = await import("../bdd/bdd.js");

describe("modèles Sequelize", () => {
    it.each([
        ["articles", () => Article, ["id", "titre", "url", "contenu", "source", "embedding", "date_ajout"]],
        ["clusters", () => Cluster, ["id", "topic_id", "titre", "date_run"]],
        ["cluster_articles", () => ClusterArticle, ["cluster_id", "article_id"]],
        ["resumes", () => Resume, ["id", "cluster_id", "cluster_id_fk", "titre", "resume", "date_resume", "prix", "nb_articles_rss"]],
    ])("table %s et ses colonnes", (table, modele, colonnes) => {
        const m = modele();
        expect(m.getTableName()).toBe(table);
        const reelles = Object.keys(m.getAttributes());
        expect(reelles).toEqual(expect.arrayContaining(colonnes));
        // Sequelize ajoute parfois un id implicite à la table de liaison
        expect(reelles.filter(c => !colonnes.includes(c) && c !== "id")).toEqual([]);
        expect(m.options.timestamps).toBe(false);
    });

    it("déclare les associations", () => {
        expect(Object.keys(Cluster.associations).sort()).toEqual(["articles", "resumes"]);
        expect(Object.keys(Article.associations)).toEqual(["clusters"]);
        expect(Object.keys(Resume.associations)).toEqual(["cluster"]);
    });

    it("identifiants de cluster entiers", () => {
        expect(Resume.getAttributes().cluster_id.type.key).toBe("INTEGER");
        expect(Cluster.getAttributes().topic_id.type.key).toBe("INTEGER");
    });
});
