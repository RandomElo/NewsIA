// Lecture unique de la configuration (.env en local, variables du conteneur sinon).
import dotenv from "dotenv";

dotenv.config();

export const { BDD_URL, PORT_EXPRESS = "8100" } = process.env;
