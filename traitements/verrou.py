"""Un seul traitement à la fois (traitement, bilan, rattrapage), par le cron comme à la main."""
import fcntl
from contextlib import contextmanager

from traitements.journal import log

CHEMIN = "/tmp/newsia.lock"


@contextmanager
def verrou():
    """Donne True si le verrou est pris, False si un autre traitement tourne déjà."""
    with open(CHEMIN, "w") as fichier:
        try:
            fcntl.flock(fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log.warning("[!] Un autre traitement est déjà en cours, rien n'est lancé")
            yield False
            return
        yield True
