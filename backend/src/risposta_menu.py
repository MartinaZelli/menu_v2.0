from datetime import date

from pydantic import BaseModel, Field

from src.costanti import PERSONE_DEFAULT, PERSONE_MASSIME
from src.enums import Giorni_settimana
from src.piatto import PiattoNelMenu
from src.richiesta_menu import SlotMenu


class Pasti(BaseModel):
    # Liste perche' un pasto puo' avere piu' piatti: oggi pietanza ed
    # eventuale contorno, distinti dal campo "ruolo".
    pranzo : list[PiattoNelMenu] = []
    cena : list[PiattoNelMenu] = []

class Pasti_settimana(BaseModel):
    lunedi: Pasti
    martedi: Pasti
    mercoledi: Pasti
    giovedi: Pasti
    venerdi: Pasti
    sabato: Pasti
    domenica: Pasti

class PresenzaSlot(SlotMenu):
    """Persone di un singolo pasto, quando sono diverse da quelle della settimana.

    0 = a quel pasto non mangia nessuno: il pasto resta nel menu ma non entra
    nella lista della spesa.
    """

    persone: int = Field(ge=0, le=PERSONE_MASSIME)


class Risposta(BaseModel):
    giorno_inizio_settimana : Giorni_settimana = Giorni_settimana.LUNEDI
    data_inizio_settimana : date
    tabella : Pasti_settimana
    # Persone a tavola nella settimana; le eccezioni pasto per pasto stanno in
    # presenze. Entrambi con un default: un client che non li manda (il
    # generatore, i client di prima) ottiene il comportamento di sempre.
    persone: int = Field(default=PERSONE_DEFAULT, ge=1, le=PERSONE_MASSIME)
    presenze: list[PresenzaSlot] = []



class SettimanaRiepilogo(BaseModel):
    """Una riga dell'elenco dei menu salvati: basta a sceglierne uno da aprire."""

    data_inizio: date
    pasti: int
