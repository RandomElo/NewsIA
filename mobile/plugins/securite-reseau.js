// HTTP en clair réservé aux noms en .home (l'API de News IA, derrière Caddy), interdit partout ailleurs.
const fs = require('fs');
const path = require('path');

const config = (contenu) => `<?xml version="1.0" encoding="utf-8"?>
<network-security-config>
${contenu}
</network-security-config>
`;

const RELEASE = config(`    <base-config cleartextTrafficPermitted="false" />
    <domain-config cleartextTrafficPermitted="true">
        <domain includeSubdomains="true">home</domain>
    </domain-config>`);

// Build de développement seulement : le serveur Metro est joint en clair.
const DEBUG = config('    <base-config cleartextTrafficPermitted="true" />');

module.exports = function securiteReseau(expoConfig) {
    // Chargé ici : les tests lisent RELEASE sans installer Expo
    const { withAndroidManifest, withDangerousMod } = require('expo/config-plugins');
    const avecManifeste = withAndroidManifest(expoConfig, (c) => {
        const application = c.modResults.manifest.application[0];
        application.$['android:networkSecurityConfig'] = '@xml/securite_reseau';
        return c;
    });
    return withDangerousMod(avecManifeste, ['android', (c) => {
        for (const [variante, xml] of [['main', RELEASE], ['debug', DEBUG]]) {
            const dossier = path.join(c.modRequest.platformProjectRoot, 'app/src', variante, 'res/xml');
            fs.mkdirSync(dossier, { recursive: true });
            fs.writeFileSync(path.join(dossier, 'securite_reseau.xml'), xml);
        }
        return c;
    }]);
};
module.exports.RELEASE = RELEASE;
