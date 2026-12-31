"""Fenêtre de temps, journal, configuration, embeddings, client LiteLLM, notifications."""
import json
import logging
from datetime import datetime
from pathlib import Path

import pytest
import requests

from traitements import alerte, journal, notification, periode
from traitements.bdd import communs
from traitements.config import interets, veille as config_veille
from traitements.llm import client

RACINE = Path(__file__).resolve().parents[2]


# ── periode / journal ────────────────────────────────────────────────────────
def test_fin_vaut_none_par_defaut():
    assert periode.fin() is None


def test_definir_fin_est_relue():
    instant = datetime(2026, 1, 5, 22, 50)
    periode.definir_fin(instant)
    assert periode.fin() == instant


def test_journal():
    assert journal.log.name == "newsia"
    assert journal.log.level == logging.INFO


# ── configuration ────────────────────────────────────────────────────────────
def test_sources_de_veille_valides():
    for source in config_veille.SOURCES:
        assert source["lien"].startswith("https://")
        assert source["source"]
    liens = [s["lien"] for s in config_veille.SOURCES]
    assert len(liens) == len(set(liens))


def test_durees_veille():
    c = config_veille
    assert (c.PAR_SOURCE, c.NOTE_MIN, c.MAX_PAR_SOURCE, c.MAX_PAR_PASSAGE, c.AGE_MAX_JOURS) == (8, 7, 2, 10, 7)


def test_sources_de_veille_ajoutees():
    noms = {s["source"] for s in config_veille.SOURCES}
    assert {"The Verge IA", "MIT Technology Review", "Google AI", "Schneier on Security", "SecurityWeek",
            "Smashing Magazine", "IT-Connect", "React", "Tailscale"} <= noms


def test_interets():
    assert interets.MOTS_CLES_INTERETS == interets.ENTREPRISES + interets.SUJETS
    assert all(t.startswith("$") for t in interets.MOTS_CLES_SENSIBLES)


def test_flux_rss_bien_formes():
    donnees = json.loads((RACINE / "traitements" / "rss" / "fluxRSS.json").read_text(encoding="utf-8"))
    flux = [f for groupe in donnees[0]["actualites"].values() for f in groupe]
    assert len(flux) > 10
    for element in flux:
        assert element["lien"].startswith(("http://", "https://")), element


# ── embeddings ───────────────────────────────────────────────────────────────
@pytest.fixture
def embeddings_factices(monkeypatch):
    appels = []

    def poster(endpoint, payload):
        appels.append((endpoint, payload))
        return {"data": [{"embedding": [float(len(t))]} for t in payload["input"]]}

    monkeypatch.setattr(communs, "appeler_litellm", poster)
    return appels


@pytest.mark.parametrize("texte,attendu", [("", 0), ("abc", 0), ("abcd", 1), ("a" * 41, 10)])
def test_count_tokens(texte, attendu):
    assert communs.count_tokens(texte) == attendu


def test_bulk_embed_appelle_le_modele(embeddings_factices):
    assert communs.bulk_embed(["ab", "abc"]) == [[2.0], [3.0]]
    assert embeddings_factices == [("embeddings", {"model": "voyage/voyage-4", "input": ["ab", "abc"]})]


def test_bulk_embed_refuse_plus_de_1000_textes(embeddings_factices):
    with pytest.raises(AssertionError):
        communs.bulk_embed(["x"] * 1001)
    assert embeddings_factices == []


def test_batches_vides_pour_liste_vide():
    assert communs.dispatch_batches([]) == []


def test_batches_couvrent_chaque_indice_une_fois():
    textes = ["a" * (4 * n) for n in (10, 20000, 5, 20000, 100)]
    batches = communs.dispatch_batches(textes)
    assert sorted(i for b in batches for i in b) == list(range(5))
    for batch in batches:
        assert batch
        assert sum(communs.count_tokens(textes[i]) for i in batch) <= communs.MAX_TOKENS


def test_batches_limites_a_1000_textes():
    batches = communs.dispatch_batches(["abcd"] * 2500)
    assert [len(b) for b in batches] == [1000, 1000, 500]


def test_embedder_conserve_l_ordre_d_entree(embeddings_factices):
    textes = ["a", "a" * 100000, "aaa", "a" * 90000]
    limite = communs.MAX_TOKENS * 4
    assert communs.embedder_textes(textes) == [[float(min(len(t), limite))] for t in textes]


def test_embedder_liste_vide(embeddings_factices):
    assert communs.embedder_textes([]) == []
    assert embeddings_factices == []


def test_generer_embedding(embeddings_factices):
    assert communs.generer_embedding("abcd") == [4.0]


def test_texte_trop_long_sans_batch_vide():
    assert all(communs.dispatch_batches(["a" * (communs.MAX_TOKENS * 4 + 8)]))


# ── client LiteLLM ───────────────────────────────────────────────────────────
class Reponse:
    def __init__(self, corps=None, entetes=None, statut=200):
        self.corps, self.headers, self.status_code = corps, entetes or {}, statut

    def json(self):
        return self.corps

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def chat(contenu="ok"):
    return {"choices": [{"message": {"content": contenu}}]}


def test_session_retente_les_post():
    retry = client._session.get_adapter("http://x").max_retries
    assert retry.total == 5
    assert set(retry.status_forcelist) == {429, 500, 502, 503, 504}
    assert "POST" in retry.allowed_methods
    assert retry.raise_on_status is False
    assert client._session.headers["Authorization"].startswith("Bearer ")
    assert client.TIMEOUT == (10, 180)


def test_appeler_litellm(monkeypatch):
    vus = []
    monkeypatch.setattr(client, "LITELLM_URL", "http://127.0.0.1:1")
    monkeypatch.setattr(client._session, "post", lambda url, **k: vus.append((url, k)) or Reponse({"a": 1}))
    assert client.appeler_litellm("embeddings", {"m": 1}) == {"a": 1}
    assert vus == [("http://127.0.0.1:1/embeddings", {"json": {"m": 1}, "timeout": (10, 180)})]


def test_appeler_litellm_leve_les_erreurs_http(monkeypatch):
    monkeypatch.setattr(client._session, "post", lambda url, **k: Reponse(statut=500))
    with pytest.raises(requests.RequestException):
        client.appeler_litellm("embeddings", {})


@pytest.mark.parametrize("entetes,cout", [({"x-litellm-response-cost": "0.0123"}, 0.0123), ({}, 0.0),
                                          ({"x-litellm-response-cost": ""}, 0.0)])
def test_appeler_chat_retourne_contenu_et_cout(monkeypatch, entetes, cout):
    vus = []
    monkeypatch.setattr(client._session, "post", lambda url, **k: vus.append(url) or Reponse(chat("salut"), entetes))
    assert client.appeler_chat({}) == ("salut", cout)
    assert vus[0].endswith("/chat/completions")


# ── ntfy et alerte Discord ───────────────────────────────────────────────────
@pytest.fixture
def posts(monkeypatch):
    envois = []
    monkeypatch.setattr(requests, "post", lambda url, **k: envois.append((url, k)) or Reponse())
    return envois


def test_notification_sans_topic_n_envoie_rien(monkeypatch, posts):
    monkeypatch.setattr(notification, "NTFY_TOPIC", None)
    notification.envoyer_notification("t", "m")
    assert posts == []


def test_notification_en_json(monkeypatch, posts):
    monkeypatch.setattr(notification, "NTFY_TOPIC", "sujet-test")
    notification.envoyer_notification("Titre é", "m", ["newspaper"])
    url, options = posts[0]
    assert url == "https://ntfy.sh/"
    assert options["json"] == {"topic": "sujet-test", "title": "Titre é", "message": "m", "tags": ["newspaper"]}
    assert options["timeout"] == 15


def test_notification_ne_leve_jamais(monkeypatch):
    monkeypatch.setattr(notification, "NTFY_TOPIC", "sujet-test")

    def panne(*a, **k):
        raise requests.ConnectionError("hs")

    monkeypatch.setattr(requests, "post", panne)
    notification.envoyer_notification("t", "m")


def test_alerte_sans_webhook(monkeypatch, posts):
    monkeypatch.delenv("DISCORD_WEBHOOK", raising=False)
    alerte.main()
    assert posts == []


@pytest.mark.parametrize("argv,attendu", [(["alerte", "raté"], "raté"),
                                          (["alerte"], "Échec du traitement NewsIA")])
def test_alerte_discord(monkeypatch, posts, argv, attendu):
    monkeypatch.setenv("DISCORD_WEBHOOK", "http://127.0.0.1:1/webhook")
    monkeypatch.setattr("sys.argv", argv)
    alerte.main()
    corps = posts[0][1]["json"]
    assert corps["embeds"][0]["description"] == attendu
    assert corps["allowed_mentions"] == {"parse": ["everyone"]}


def test_alerte_en_echec_ne_leve_pas(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK", "http://127.0.0.1:1/webhook")

    def panne(*a, **k):
        raise requests.Timeout("lent")

    monkeypatch.setattr(requests, "post", panne)
    alerte.main()
