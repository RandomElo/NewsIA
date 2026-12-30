// Tests de l'appli mobile sans toucher à mobile/ : les modules natifs sont remplacés par des simulations.
import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

const ici = (chemin) => fileURLToPath(new URL(chemin, import.meta.url));
const simule = (nom, fichier) => ({ find: new RegExp(`^${nom}$`), replacement: ici(`./simules/${fichier}.js`) });
const local = (nom) => ({ find: new RegExp(`^${nom}(/.*)?$`), replacement: ici(`./node_modules/${nom}`) + "$1" });

export default defineConfig({
    oxc: { include: /\.js$/, exclude: /node_modules/, lang: "jsx", jsx: { runtime: "automatic" } },
    resolve: {
        alias: [
            local("react"),
            local("react-test-renderer"),
            simule("react-native", "react-native"),
            simule("react-native-safe-area-context", "safe-area"),
            simule("react-native-calendars", "calendars"),
            simule("lucide-react-native", "icones"),
            simule("expo-status-bar", "status-bar"),
            simule("expo-clipboard", "clipboard"),
            simule("expo-notifications", "notifications"),
            simule("expo-task-manager", "task-manager"),
            simule("expo-background-task", "background-task"),
            simule("@react-native-async-storage/async-storage", "async-storage"),
            // src/config.js (adresses privées, hors git) n'est jamais lu
            simule("\\.\\./config", "config"),
        ],
    },
    server: { fs: { allow: [ici("../..")] } },
    test: {
        env: { TZ: "Europe/Paris" },
        setupFiles: [ici("./preparation.js")],
        include: ["*.test.js"],
    },
});
