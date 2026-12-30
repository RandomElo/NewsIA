import app from "./app.js";
import { bdd } from "./bdd/bdd.js";
import { PORT_EXPRESS } from "./config.js";

app.listen(PORT_EXPRESS, () => console.log(`[+] API à l'écoute sur le port ${PORT_EXPRESS}`));

// Sequelize ne se connecte qu'à la première requête : on vérifie tout de suite et on le dit
bdd.authenticate?.()
    .then(() => console.log("[+] Connexion BDD réussie"))
    .catch(e => console.error(`[!] Base injoignable : ${e.message}`));
