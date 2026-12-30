from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
HEURE_TRAITEMENT = time(23, 50)

# Fin de la fenêtre de 24 h traitée, en UTC sans fuseau (comme les colonnes de la BDD).
# Fixée au début de chaque traitement : tous ses résumés portent cette date, et un nouvel
# essai reprend exactement la même fenêtre. None : les requêtes utilisent NOW().
_fin: datetime | None = None


def definir_fin(instant_utc: datetime | None) -> None:
    global _fin
    _fin = instant_utc


def fin() -> datetime | None:
    """À passer en paramètre SQL sous la forme COALESCE(%s::timestamp, NOW())."""
    return _fin


def maintenant_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, second=0, microsecond=0)


# Un jour de résumés va de midi à midi (heure de Paris) : un traitement de 23h50 qui finit
# après minuit reste rattaché au bon jour.
def jour_de(instant_utc: datetime) -> date:
    local = instant_utc.replace(tzinfo=timezone.utc).astimezone(PARIS)
    return (local - timedelta(hours=12)).date()


def _en_utc(instant_paris: datetime) -> datetime:
    return instant_paris.astimezone(timezone.utc).replace(tzinfo=None)


def fin_de_fenetre(jour: date) -> datetime:
    """23h50 heure de Paris ce jour-là, en UTC sans fuseau comme les colonnes de la BDD."""
    return _en_utc(datetime.combine(jour, HEURE_TRAITEMENT, tzinfo=PARIS))


def bornes_du_jour(jour: date) -> tuple[datetime, datetime]:
    midi = time(12, 0)
    return (_en_utc(datetime.combine(jour, midi, tzinfo=PARIS)),
            _en_utc(datetime.combine(jour + timedelta(days=1), midi, tzinfo=PARIS)))
