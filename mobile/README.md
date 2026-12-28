# Articles du jour

Application React Native (Expo) pour consulter les articles publiés par ton
serveur, avec une page unique : article du jour + calendrier pour revenir aux
jours précédents.

## 1. Configuration (à faire avant tout)

Copie `src/config.exemple.js` en `src/config.js` (ce fichier est ignoré par git, il garde tes adresses privées), puis ouvre `src/config.js` :

```js
export const LAN_URL = 'http://adresse-lan:8100';          // <-- à remplacer
export const TAILSCALE_URL = 'http://adresse-tailscale:8100'; // <-- à remplacer
```

- `LAN_URL` : l'adresse de ton serveur sur le réseau local.
- `TAILSCALE_URL` : mets l'adresse Tailscale de ton
  serveur. Tu peux la trouver avec la commande `tailscale ip` sur la machine
  qui héberge le serveur, ou via l'app Tailscale (adresse au format `100.x.x.x`).

L'app regarde l'adresse IP du téléphone au démarrage :
- si elle commence par un des préfixes de `LAN_IP_PREFIXES` (donc tu es sur le WiFi de la maison) →
  elle utilise `LAN_URL`
- sinon (4G, autre WiFi avec Tailscale actif...) → elle utilise `TAILSCALE_URL`

Si ton réseau maison a un autre préfixe, ajuste `LAN_IP_PREFIXES`.

## 2. API utilisée

L'app appelle `GET {baseUrl}/resumes/AAAA-MM-JJ` et lit la réponse
`{ date, nbArticlesRecuperes, resumes: [{ titre, resume, prix, sources }] }`
(voir `src/api/articles.js`).

Les résumés sont générés chaque soir à 23 h 50 : à l'ouverture, l'app affiche
donc l'édition de la veille. L'en-tête indique le nombre d'articles collectés
et le coût GPT de la journée (somme des `prix`), et un sommaire en haut de la
liste permet d'aller directement à un résumé.

Quand l'app revient au premier plan, elle recharge la journée affichée, et
passe à la nouvelle édition si on était sur la précédente.

## 3. Cache hors-ligne

Les résumés consultés sont sauvegardés sur le téléphone (AsyncStorage). Les
jours anciens sont chargés depuis le cache s'ils sont disponibles, sinon
depuis le serveur. La dernière édition est toujours redemandée au serveur, et
une journée vide n'est jamais mise en cache. Le cache est nettoyé au-delà de
~1 mois (réglable via `CACHE_MAX_DAYS` dans `src/config.js`).

## Notifications

Les notifications ne passent pas par l'app : Android repousse les tâches de fond
pendant la nuit. C'est le serveur qui envoie une notification ntfy à la fin de
`traitements/main.py` (« 9 articles à lire », avec le coût). Il suffit
d'installer l'app ntfy sur le téléphone et de s'abonner au topic défini par la
variable `NTFY_TOPIC` du serveur.

## 4. Installation et lancement (développement)

Prérequis : Node.js installé, et l'app **Expo Go** sur ton téléphone Android
(disponible sur le Play Store).

```bash
cd mon-app-articles
npm install
npx expo start
```

Scanne le QR code affiché avec l'app Expo Go (ton téléphone et ton ordinateur
doivent être sur le même réseau, ou utilise le mode tunnel d'Expo).

## 5. Générer un APK (pour installer sans Expo Go)

La solution la plus simple est EAS Build (gratuit pour un usage personnel) :

```bash
npm install -g eas-cli
eas login
eas build:configure
eas build -p android --profile preview
```

Le lien de téléchargement de l'APK te sera donné à la fin du build. Tu pourras
ensuite l'installer directement sur ton téléphone Android (active "Sources
inconnues" si demandé).

## Structure du projet

```
mon-app-articles/
├── App.js                    # Point d'entrée
├── app.json                  # Config Expo (nom, package Android...)
├── src/
│   ├── config.js             # Adresses serveur + réglages cache
│   ├── api/articles.js       # Appel à l'API
│   ├── components/
│   │   └── ArticleCard.js    # Affichage d'un article
│   ├── screens/
│   │   └── HomeScreen.js     # Écran principal (date + calendrier + liste)
│   └── utils/
│       ├── network.js        # Détection LAN vs Tailscale
│       ├── dates.js           # Conversion de formats de date
│       └── cache.js           # Cache AsyncStorage
```


<a href="https://www.flaticon.com/free-icons/article" title="article icons">Article icons created by Freepik - Flaticon</a>