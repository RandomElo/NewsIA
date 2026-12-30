"""Crontab, entrypoint et fichiers Docker."""
import importlib.metadata
import importlib.util
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[2]
CRONTAB = (RACINE / "traitements" / "crontab").read_text(encoding="utf-8")
JOBS = [ligne.split(maxsplit=6) for ligne in CRONTAB.splitlines() if re.match(r"^[\d*]", ligne)]


def horaire(module):
    return next(" ".join(j[:5]) for j in JOBS if f"-m {module} " in j[6] + " ")


@pytest.mark.parametrize("module,attendu", [
    ("traitements.rss.collecte", "1 0,3,6,9,12,15,18,21 * * *"),
    ("traitements.main", "50 23 * * 1-5"),
    ("traitements.hebdo", "50 23 * * 0"),
    ("traitements.veille", "0 7,19 * * *"),
    ("traitements.rattrapage --essai", "30 1 * * 2-6"),
    ("traitements.rattrapage --manquants", "30 6 * * 2-6"),
])
def test_horaires(module, attendu):
    assert horaire(module) == attendu


def test_modules_lances_existent():
    modules = re.findall(r"-m (traitements[\w.]*)", CRONTAB)
    assert modules
    for module in modules:
        assert importlib.util.find_spec(module), module


def test_echecs_alertes():
    for module in ("traitements.main", "traitements.hebdo", "traitements.rattrapage"):
        ligne = next(j[6] for j in JOBS if f"-m {module} " in j[6])
        assert "|| python -m traitements.alerte" in ligne


def test_crontab_finit_par_une_ligne_complete():
    assert CRONTAB.endswith("\n")


def test_entrypoint_syntaxe():
    subprocess.run(["bash", "-n", str(RACINE / "traitements" / "entrypoint.sh")], check=True)


def ecrire_environnement(tmp_path, environnement):
    """Exécute la seule partie de l'entrypoint qui écrit l'environnement, vers un dossier temporaire."""
    script = (RACINE / "traitements" / "entrypoint.sh").read_text(encoding="utf-8")
    debut = script.split('echo "[entrypoint]')[0]
    cible = tmp_path / "newsia.env"
    subprocess.run(["bash", "-c", debut.replace("/etc/newsia.env", shlex.quote(str(cible)))], check=True,
                   env={"PATH": "/usr/bin:/bin", "UTILISATEUR_CRON": str(os.getuid()), **environnement})
    return cible


def test_entrypoint_transmet_les_variables_telles_quelles(tmp_path):
    valeur = "a b$HOME#c'd\"e`id`\nf"
    cible = ecrire_environnement(tmp_path, {"NTFY_TOPIC": valeur, "no_proxy": "x", "HOME": "/root"})
    contenu = cible.read_text()
    assert "no_proxy" not in contenu and "HOME=\"/root\"" not in contenu
    lu = subprocess.run(["bash", "-c", f'. {shlex.quote(str(cible))} && printf %s "$NTFY_TOPIC"'],
                        check=True, capture_output=True, text=True, env={}).stdout
    assert lu == valeur


def test_environnement_protege(tmp_path):
    cible = ecrire_environnement(tmp_path, {"NTFY_TOPIC": "sujet"})
    ecrire_environnement(tmp_path, {"NTFY_TOPIC": "redémarrage"})  # rejouable
    assert cible.stat().st_mode & 0o077 == 0


def test_taches_cron_chargent_l_environnement():
    assert all(ligne[6].startswith(". /etc/newsia.env && cd /app && ") for ligne in JOBS)


def test_aucun_secret_suivi_par_git():
    suivis = subprocess.run(["git", "ls-files"], cwd=RACINE, capture_output=True, text=True, check=True).stdout.split()
    assert not [f for f in suivis if Path(f).name.startswith(".env") and Path(f).name != ".env.example"]
    assert "mobile/src/config.js" not in suivis


# ── durcissement, dépendances, exposition ────────────────────────────────────
def lire(chemin):
    return (RACINE / chemin).read_text(encoding="utf-8")


def service(nom):
    bloc = lire("docker-compose.yml").split(f"\n  {nom}:\n")[1]
    return re.split(r"\n  \w+:\n|\nnetworks:", bloc)[0]


def test_python_des_tests_identique_a_l_image():
    assert sys.version_info[:2] == (3, 11)
    assert re.search(r"^FROM python:3\.11[.\d]*-slim", lire("traitements/Dockerfile"), re.M)


def epingles():
    return dict(re.findall(r"^([A-Za-z0-9_.\-]+)(?:\[\w,\-]+\])?==([^\s;\\]+)",
                           lire("traitements/requirements.txt"), re.M))


def test_dependances_figees_avec_empreintes():
    paquets = epingles()
    texte = lire("traitements/requirements.txt")
    assert {"requests", "playwright", "newspaper4k", "scikit-learn", "psycopg2-binary"} <= set(paquets)
    assert "newspaper3k" not in paquets
    assert texte.count("--hash=sha256:") >= len(paquets)
    for nom, version in paquets.items():  # ce que les tests exécutent est ce que l'image installe
        assert importlib.metadata.version(nom) == version, nom


def test_images_epinglees():
    for dockerfile, base in (("traitements/Dockerfile", "python:3.11"), ("api/Dockerfile", "node:24"),
                             ("tests/Dockerfile", "python:3.11")):
        assert re.search(rf"^FROM {base}[.\d]*-slim@sha256:[0-9a-f]{{64}}", lire(dockerfile), re.M), dockerfile


def test_conteneurs_durcis():
    assert re.search(r"^USER node$", lire("api/Dockerfile"), re.M)
    for nom in ("api", "traitements"):
        assert "no-new-privileges:true" in service(nom)
        assert re.search(r"cap_drop:\s*\[?\s*-?\s*ALL", service(nom))
    assert "seccomp=traitements/seccomp-chromium.json" in service("traitements")
    # tests/images.sh démarre le conteneur avec ces mêmes capacités
    capacites = re.search(r"cap_add: \[([^\]]+)\]", service("traitements"))[1].split(", ")
    assert capacites == re.findall(r"--cap-add (\w+)", lire("tests/images.sh"))
    for ligne in (j[5] for j in JOBS):
        assert ligne == "newsia", "les tâches cron ne tournent pas en root"


def test_port_publie_en_local_seulement():
    assert re.findall(r'-\s*"?([\d.]*:?\d+:\d+)"?', service("api")) == ["127.0.0.1:8100:8100"]
    assert "ports:" not in service("traitements")


def test_aucune_ip_du_reseau_en_dur():
    motif = re.compile(r"\b(192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+)\b(?!/\d)")  # une plage (/10) n'est pas une machine
    suivis = subprocess.run(["git", "ls-files", "api", "traitements", "mobile", "docs", "db", "docker-compose.yml",
                             "README.md", ".env.example"],
                            cwd=RACINE, capture_output=True, text=True, check=True).stdout.split()
    fautifs = [f for f in suivis if not f.startswith("api/tests/") and not f.endswith((".png", ".jpg", "lock.json"))
               and motif.search(lire(f))]
    assert fautifs == []


def test_un_compte_postgres_par_service():
    assert "BDD_URL: ${BDD_URL_API:-${BDD_URL}}" in service("api")
    assert "BDD_URL: ${BDD_URL_TRAITEMENTS:-${BDD_URL}}" in service("traitements")


def test_chaque_service_ne_recoit_que_ses_variables():
    def variables(nom):
        bloc = service(nom).split("    environment:\n")[1]
        return set(re.findall(r"^      (\w+):", re.split(r"^    \w", bloc, flags=re.M)[0], re.M))

    assert not re.search(r"(^|\s)\.env\s*$", service("api") + service("traitements"), re.M)
    assert variables("api") == {"BDD_URL", "PORT_EXPRESS"}
    lues = {v for f in (RACINE / "traitements").rglob("*.py")
            for v in re.findall(r'getenv\("(\w+)"', f.read_text(encoding="utf-8"))}
    # DISCORD_WEBHOOK vient de .env.discord ; DEBUG_DIR est un réglage de dépannage
    assert variables("traitements") == lues - {"DISCORD_WEBHOOK", "DEBUG_DIR"}
