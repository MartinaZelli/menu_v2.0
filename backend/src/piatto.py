from pydantic import BaseModel, Field, field_validator

from src.enums import Proteina, Ruolo, Stagione, Tipologia
from src.ingredienti import Ricetta


class PiattoBase(BaseModel):
    """Campi comuni a un piatto, indipendenti dal fatto che esista gia'."""

    nome: str
    # Il campo "descrizione" e' stato rimosso: era dichiarato qui ma la colonna
    # corrispondente non esiste in PiattoDB, quindi l'API restituiva sempre
    # null. Non e' stata aggiunta la colonna perche' Base.metadata.create_all()
    # NON esegue ALTER TABLE: sulle tabelle gia' esistenti dei due laboratori
    # (che hanno volumi persistenti) la colonna non comparirebbe, e ogni query
    # fallirebbe con "Unknown column". L'app partirebbe comunque - l'engine e'
    # lazy - lasciando un'applicazione morta con HAProxy verde, dato che
    # controlla un file statico. Se un giorno servira' davvero, e' un
    # intervento a se' con un passo di migrazione esplicito.
    proteina: Proteina | None = None
    # stagione e tipologia sono Optional pur avendo un default.
    #
    # In Pydantic il default si applica quando il campo e' ASSENTE, non quando
    # vale None. Le colonne corrispondenti non hanno nullable=False, quindi una
    # riga con stagione NULL e' possibile: senza Optional, model_validate
    # solleverebbe e - dato che l'endpoint dichiara response_model=List[Piatto] -
    # farebbe fallire con un 500 l'INTERA risposta di /menu/elenco-piatti, che
    # e' la verifica end-to-end documentata nei due laboratori.
    stagione: Stagione | None = Stagione.GENERICO
    tempo: int
    adatto_al_lavoro: bool
    tipologia: Tipologia | None = Tipologia.UNICO
    # None = nessuno ha scelto: vale "si'". In scrittura vuol dire "non
    # toccare", cosi' un client che non conosce il campo non cancella la scelta.
    vuole_contorno: bool | None = None

    model_config = {"from_attributes": True}


class Piatto(PiattoBase):
    """Piatto gia' presente in archivio, quindi con un id.

    L'id resta obbligatorio: src/service.py lo confronta con il valore
    sentinella 999 per riconoscere i segnaposto, e il frontend lo usa per
    costruire i pasti bloccati.
    """

    id: int


class PiattoNelMenu(Piatto):
    """Un piatto collocato in un pasto del menu, con il suo ruolo.

    Classe a parte e non un campo di Piatto: Piatto descrive anche l'archivio
    (GET /menu/elenco-piatti), dove "ruolo" non avrebbe senso. Il default
    "pietanza" rende retrocompatibile il JSON: un client che non conosce il
    campo continua a funzionare.
    """

    ruolo: Ruolo = Ruolo.PIETANZA
    # Solo per i pasti fuori archivio (id sentinella): la ricetta scritta a
    # mano. Per i piatti d'archivio la ricetta sta nel database e il server
    # ignora questo campo.
    ingredienti: Ricetta | None = None


class PiattoCreate(PiattoBase):
    """Piatto da creare: non ha ancora un id, glielo assegna il database.

    Prima l'endpoint di inserimento accettava Piatto, quindi pretendeva un id
    per una riga che ancora non esisteva; il frontend aggirava il vincolo
    inviando id: 0.

    Pydantic ignora i campi in piu', quindi un client che continua a mandare
    "id" non riceve errori: la modifica e' retrocompatibile e non richiede di
    aggiornare frontend e backend insieme.
    """

    # Vincoli solo in creazione, non in PiattoBase: Piatto serve anche a
    # leggere le righe gia' presenti, e una riga storica "imperfetta" non deve
    # far fallire l'intero /menu/elenco-piatti.
    tempo: int = Field(ge=0)
    # None = la ricetta non si tocca: aggiungi-piatto dei laboratori e i client
    # che non conoscono il campo si comportano come prima. Una lista (anche
    # vuota) sostituisce la ricetta.
    ingredienti: Ricetta | None = None

    @field_validator("nome")
    @classmethod
    def nome_non_vuoto(cls, valore: str) -> str:
        """Toglie gli spazi ai bordi e rifiuta un nome vuoto.

        Con l'inserimento a righe multiple, una riga lasciata vuota per
        distrazione e' il caso piu' frequente: meglio un 422 sulla riga giusta
        che un piatto senza nome in archivio.
        """
        pulito = valore.strip()
        if not pulito:
            raise ValueError("il nome non puo' essere vuoto")
        return pulito
