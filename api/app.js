import express from "express";
import helmet from "helmet";
import compression from "compression";
import rateLimit from "express-rate-limit";
import resumes from "./routes/resumes.js";
import collectes from "./routes/collectes.js";
import veille from "./routes/veille.js";
import { erreurs } from "./erreurs.js";

// Large pour un téléphone, assez bas pour qu'une boucle ne charge pas la base partagée.
// La limite est comptée par appareil, d'après le X-Forwarded-For de Caddy.
export const REQUETES_PAR_MINUTE = 300;

const app = express();
app.disable("x-powered-by");
// Un seul relais devant l'API (Caddy) : seule l'adresse qu'il ajoute est crue
app.set("trust proxy", 1);
// Pas de HSTS ni de montée forcée en https : l'API est servie en http sur le réseau local
app.use(helmet({ strictTransportSecurity: false, contentSecurityPolicy: { directives: { upgradeInsecureRequests: null } } }));
app.use(rateLimit({ windowMs: 60_000, limit: REQUETES_PAR_MINUTE, standardHeaders: "draft-8", legacyHeaders: false }));
app.use(compression());

app.use("/resumes", resumes);
app.use("/collectes", collectes);
app.use("/veille", veille);
app.use(erreurs);

export default app;
