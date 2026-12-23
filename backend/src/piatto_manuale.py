from pydantic import BaseModel

from src.costanti import Giorno, Momento
from src.enums import Ruolo
from src.piatto import PiattoNelMenu


# Definiamo cosa riceve il server per ogni piatto manuale
class PiattoManuale(BaseModel):
    giorno: Giorno
    momento: Momento
    # PiattoNelMenu e non Piatto: un pasto scritto a mano bloccato porta con se'
    # la sua ricetta (ingredienti), che altrimenti si perderebbe alla rigenerazione.
    piatto: PiattoNelMenu
    # Pietanza e contorno si bloccano separatamente. Default "pietanza": i
    # client che non mandano il campo si comportano come prima.
    ruolo: Ruolo = Ruolo.PIETANZA
