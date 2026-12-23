from datetime import date

from pydantic import BaseModel  # <--- Fondamentale

from src.costanti import Giorno, Momento
from src.enums import GIORNI_LAVORATIVI_DEFAULT, Giorni_settimana, Stagione
from src.piatto_manuale import PiattoManuale


class SlotMenu(BaseModel):
    """Un pasto della settimana: giorno (senza accento, es. "lunedi") e momento."""

    giorno: Giorno
    momento: Momento


class Richiesta(BaseModel):  # <--- Eredita da BaseModel
    stagioni: list[Stagione] | None = None
    tempo_massimo: int = 1000
    data_inizio_settimana: date | None = None
    giorni_lavorativi: list[Giorni_settimana] = GIORNI_LAVORATIVI_DEFAULT
    pasti_bloccati: list[PiattoManuale] | None = None
    # Pasti in cui l'utente ha scelto "nessun contorno": il generatore non ne
    # aggiunge. Campo a parte e non un pasto bloccato "vuoto": un PiattoManuale
    # contiene sempre un piatto, e qui il piatto non c'e' per definizione.
    senza_contorno: list[SlotMenu] | None = None
