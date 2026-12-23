"""Costanti della settimana condivise da piu' moduli.

Stavano in src/service.py; sono qui perche' anche src/lista_spesa.py le usa, e
service.py importa lista_spesa.py: tenerle in service.py avrebbe creato un
import circolare. service.py le reimporta, quindi `src.service.GIORNI` e
`src.service.ID_SEGNAPOSTO` continuano a funzionare.
"""

from typing import Literal, get_args

# Chiavi dei giorni SENZA accento: sono i nomi dei campi di Pasti_settimana e i
# valori della colonna pasti_salvati.giorno. Come Literal, perche' le richieste
# con un giorno o un momento inesistente ricevano un 422: accettate, il pasto
# spariva dal menu ma contava come occupato.
Giorno = Literal["lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"]
Momento = Literal["pranzo", "cena"]
GIORNI: list[str] = list(get_args(Giorno))
MOMENTI: list[str] = list(get_args(Momento))

# Valore sentinella dei pasti che non corrispondono a un piatto in archivio:
# i segnaposto "Manca ..." del generatore, i pasti scritti a mano e quelli
# staccati da un piatto modificato o eliminato.
ID_SEGNAPOSTO: int = 999

# Persone a tavola quando non e' indicato: e' anche il valore delle settimane
# salvate prima della 1.2.0, che non avevano la colonna.
PERSONE_DEFAULT: int = 2
# Tetto ragionevole per un menu di casa: protegge da un 2000 digitato per errore,
# che moltiplicherebbe ogni quantita' della lista.
PERSONE_MASSIME: int = 20
