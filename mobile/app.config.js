const { execSync } = require('child_process');
const base = require('./app.json').expo;

// Version automatique : MAJEUR.MINEUR de app.json + nombre de commits git.
function commits() {
  try {
    // Décalage : commits regroupés avant le push du 2026-12-30 (jamais de version en arrière).
    return String(Number(execSync('git rev-list --count HEAD', { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim()) + 22);
  } catch {
    return '0';
  }
}

const [major, minor] = base.version.split('.');
// versionCode : minutes écoulées depuis 2026-01-01 UTC, toujours croissant.
const versionCode = Math.floor((Date.now() / 1000 - 1767225600) / 60);

module.exports = {
  expo: {
    ...base,
    version: `${major}.${minor}.${commits()}`,
    android: { ...base.android, versionCode },
  },
};
