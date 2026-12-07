from datetime import date

from pydantic import BaseModel

from src.enums import Giorni_settimana
from src.piatto import PiattoNelMenu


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

class Risposta(BaseModel):
    giorno_inizio_settimana : Giorni_settimana = Giorni_settimana.LUNEDI
    data_inizio_settimana : date
    tabella : Pasti_settimana
                  


class SettimanaRiepilogo(BaseModel):
    """Una riga dell'elenco dei menu salvati: basta a sceglierne uno da aprire."""

    data_inizio: date
    pasti: int
