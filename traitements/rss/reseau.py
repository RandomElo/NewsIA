"""
Filtre des liens venant de flux RSS quelconques : seul le web public est joignable.

- lien_autorise : contrôle de la forme, à l'ingestion (schéma, nom ou adresse visiblement internes).
- demarrer_proxy : proxy local par lequel passent requests et Chromium. Il contrôle l'adresse
  réellement jointe à chaque connexion, donc aussi les redirections, les sous-ressources d'une page
  et un nom public qui pointe vers le réseau interne.
"""
import ipaddress
import selectors
import socket
import socketserver
import threading
from urllib.parse import urlsplit

from traitements.journal import log

# Statut renvoyé par le proxy : différent de 401/402/403, qui déclenchent les proxys anti-paywall
STATUT_BLOQUE = 451
ENTETE_BLOQUE = "X-NewsIA-Bloque"

_SUFFIXES_INTERNES = (".home", ".local", ".localhost", ".internal", ".lan", ".home.arpa")
_TAILLE_MAX_ENTETES = 64 * 1024
_DELAI = 60


class LienInterdit(ValueError):
    pass


def _ip_publique(texte: str) -> bool:
    ip = ipaddress.ip_address(texte.split("%")[0])
    if ip.version == 6:
        ip = ip.ipv4_mapped or ip.sixtofour or ip
        if ip.version == 6 and ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64
            ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    # is_global exclut boucle locale, réseaux privés, lien local et 100.64.0.0/10 (Tailscale)
    return ip.is_global and not ip.is_multicast


def lien_autorise(url: str) -> bool:
    try:
        parties = urlsplit(url)
        parties.port  # lève ValueError hors 0-65535
        hote = (parties.hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    if parties.scheme not in ("http", "https") or not hote or "%" in hote or "\\" in url:
        return False
    try:
        return _ip_publique(hote)
    except ValueError:
        pass  # ce n'est pas une adresse : un nom
    dernier = hote.rsplit(".", 1)[-1]
    # Sans point : service Docker (postgres, litellm). Dernier label numérique : IPv4 déguisée (127.1)
    if "." not in hote or dernier.isdigit() or dernier.startswith("0x"):
        return False
    return not hote.endswith(_SUFFIXES_INTERNES)


def exiger_lien_autorise(url: str) -> None:
    if not lien_autorise(url):
        raise LienInterdit(f"Lien refusé : {url[:200]}")


def adresses_publiques(hote: str, port: int) -> list[str]:
    """Adresses du nom ; LienInterdit dès qu'une seule n'est pas publique."""
    adresses = [info[4][0] for info in socket.getaddrinfo(hote, port, type=socket.SOCK_STREAM)]
    if not adresses or not all(_ip_publique(a) for a in adresses):
        raise LienInterdit(f"Adresse interne refusée pour {hote}")
    return adresses


def _connecter(hote: str, port: int) -> socket.socket:
    erreur: OSError = OSError(f"Aucune adresse pour {hote}")
    # On se connecte à l'adresse contrôlée, pas au nom : une seconde résolution ne peut rien changer
    for adresse in adresses_publiques(hote, port):
        try:
            return socket.create_connection((adresse, port), timeout=_DELAI)
        except OSError as e:
            erreur = e
    raise erreur


def _relayer(client: socket.socket, serveur: socket.socket) -> None:
    with selectors.DefaultSelector() as choix:
        choix.register(client, selectors.EVENT_READ, serveur)
        choix.register(serveur, selectors.EVENT_READ, client)
        while True:
            prets = choix.select(timeout=_DELAI)
            if not prets:
                return
            for cle, _ in prets:
                donnees = cle.fileobj.recv(65536)
                if not donnees:
                    return
                cle.data.sendall(donnees)


def _reponse(statut: str, entete: str = "") -> bytes:
    return f"HTTP/1.1 {statut}\r\n{entete}Content-Length: 0\r\nConnection: close\r\n\r\n".encode()


class _Gestionnaire(socketserver.BaseRequestHandler):
    def handle(self):
        client = self.request
        client.settimeout(_DELAI)
        try:
            recu = b""
            while b"\r\n\r\n" not in recu:
                morceau = client.recv(4096)
                if not morceau or len(recu) > _TAILLE_MAX_ENTETES:
                    return
                recu += morceau
            tete, reste = recu.split(b"\r\n\r\n", 1)
            lignes = tete.decode("latin-1").split("\r\n")
            methode, cible, version = lignes[0].split(" ", 2)
            tunnel = methode == "CONNECT"
            parties = urlsplit(f"//{cible}" if tunnel else cible)
            if not tunnel and parties.scheme != "http":
                raise LienInterdit(f"Schéma refusé : {cible[:200]}")
            hote, port = parties.hostname, parties.port or (443 if tunnel else 80)
            if not hote:
                raise LienInterdit("Hôte absent")
            with _connecter(hote, port) as serveur:
                if tunnel:
                    client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    serveur.sendall(reste)
                else:
                    chemin = (parties.path or "/") + (f"?{parties.query}" if parties.query else "")
                    entetes = [ligne for ligne in lignes[1:]
                               if not ligne.lower().startswith(("connection:", "proxy-connection:"))]
                    requete = "\r\n".join([f"{methode} {chemin} {version}", *entetes, "Connection: close"])
                    serveur.sendall(requete.encode("latin-1") + b"\r\n\r\n" + reste)
                _relayer(client, serveur)
        except LienInterdit as e:
            log.warning(f"[!] {e}")
            self._repondre(_reponse(f"{STATUT_BLOQUE} Blocked", f"{ENTETE_BLOQUE}: 1\r\n"))
        except (OSError, ValueError):
            self._repondre(_reponse("502 Bad Gateway"))

    def _repondre(self, octets: bytes) -> None:
        try:
            self.request.sendall(octets)
        except OSError:
            pass


class _Serveur(socketserver.ThreadingTCPServer):
    daemon_threads = True
    request_queue_size = 64


_proxy: str | None = None
_verrou = threading.Lock()


def demarrer_proxy() -> str:
    """Adresse du proxy filtrant (démarré au premier appel, écoute sur 127.0.0.1 seulement)."""
    global _proxy
    with _verrou:
        if _proxy is None:
            serveur = _Serveur(("127.0.0.1", 0), _Gestionnaire)
            threading.Thread(target=serveur.serve_forever, daemon=True).start()
            _proxy = f"http://127.0.0.1:{serveur.server_address[1]}"
        return _proxy


def proxies() -> dict[str, str]:
    """Argument proxies= de requests et stealth_requests."""
    adresse = demarrer_proxy()
    return {"http": adresse, "https": adresse}


def proxy_navigateur() -> dict[str, str]:
    """Argument proxy= de Playwright ; <-loopback> fait passer aussi localhost par le filtre."""
    return {"server": demarrer_proxy(), "bypass": "<-loopback>"}
