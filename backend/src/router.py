from datetime import date
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import src.service
from src.database import PiattoDB, get_db
from src.enums import valore_enum
from src.ingredienti import Ingrediente, IngredienteDati, ListaSpesa, RigaIngrediente
from src.lista_spesa import leggi_lista
from src.piatto import Piatto, PiattoCreate
from src.ricette import (
    IngredienteDuplicato,
    IngredienteInUso,
    QuantitaMancanti,
    RicettaNonValida,
    UnitaDiverse,
    elenca_ingredienti,
    elimina_ingrediente,
    modifica_ingrediente,
    ricette_dei_piatti,
    salva_ricetta_piatto,
    unisci_ingredienti,
)
from src.richiesta_menu import Richiesta
from src.risposta_menu import Risposta, SettimanaRiepilogo

router = APIRouter(
    prefix="/menu",
    tags=["menu"]
)

# Nota sulle firme: questi endpoint sono "def" e non "async def".
# Le chiamate a SQLAlchemy sono I/O BLOCCANTE: dentro una funzione async
# bloccherebbero l'event loop di uvicorn, e con esso ogni altra richiesta in
# corso, compresi gli endpoint di health. FastAPI esegue automaticamente gli
# endpoint dichiarati "def" in un threadpool separato, dove il blocco e'
# innocuo. L'API esposta e' identica: cambia solo dove viene eseguito il codice.


@router.post("")
def genera_menu(richiesta: Richiesta, db: Session = Depends(get_db)) -> Risposta:
    return src.service.genera_menu_ordinato(db, richiesta)


def _errore_ricetta(e: RicettaNonValida) -> HTTPException:
    """409 con le righe della ricetta in conflitto con il catalogo.

    Chiave "ingredienti" e non "righe": in aggiungi-piatti "righe" indica gia'
    i PIATTI duplicati, e il frontend le evidenzia. "piatto" dice a quale
    piatto del batch appartiene la ricetta sbagliata.
    """
    dettaglio: dict[str, object] = {"messaggio": e.messaggio, "ingredienti": e.righe}
    if e.piatto is not None:
        dettaglio["piatto"] = e.piatto
    return HTTPException(status_code=409, detail=dettaglio)


@router.post("/salva")
def salva_menu(risposta: Risposta, db: Session = Depends(get_db)) -> dict[str, str]:
    """Salva la settimana e rigenera la sua lista della spesa (vedi il service)."""
    try:
        successo = src.service.salva_menu_settimanale(db, risposta)
    except src.service.PiattiEliminati as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except RicettaNonValida as e:
        raise _errore_ricetta(e) from e
    if not successo:
        raise HTTPException(status_code=500, detail="Errore nel salvataggio del menu")
    return {"status": "success", "message": "Menu salvato con successo"}


@router.get("/elenco-piatti", response_model=list[Piatto])
def ottieni_piatti(db: Session = Depends(get_db)) -> list[PiattoDB]:
    return db.query(PiattoDB).all()


@router.post("/aggiungi-piatto")
def aggiungi_piatto(piatto: PiattoCreate, db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        nuovo = PiattoDB(
            nome=piatto.nome,
            proteina=valore_enum(piatto.proteina),
            stagione=valore_enum(piatto.stagione),
            tempo=piatto.tempo,
            adatto_al_lavoro=piatto.adatto_al_lavoro,
            # La tipologia inviata dal client veniva scartata e sostituita da
            # "primo" fisso: ogni piatto aggiunto dall'interfaccia risultava un
            # primo, qualunque cosa fosse.
            tipologia=valore_enum(piatto.tipologia),
            vuole_contorno=piatto.vuole_contorno,
        )
        db.add(nuovo)
        if piatto.ingredienti is not None:
            db.flush()  # serve l'id del piatto a cui appoggiare la ricetta
            salva_ricetta_piatto(db, nuovo.id, piatto.ingredienti)
        db.commit()
        return {"status": "success"}
    except RicettaNonValida as e:
        db.rollback()
        raise _errore_ricetta(e) from e
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.put("/modifica-piatto/{id}")
def modifica_piatto(id: int, piatto: PiattoCreate,
                    db: Session = Depends(get_db)) -> dict[str, str | int]:
    """Modifica un piatto. I menu salvati che lo usano tengono la versione di prima.

    "pasti_staccati" dice quanti pasti dello storico sono diventati copie fuori
    archivio: il frontend lo mostra, perche' e' un effetto che l'utente deve
    conoscere.
    """
    try:
        staccati = src.service.modifica_piatto(db, id, piatto)
    except src.service.PiattoDuplicato as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    except RicettaNonValida as e:
        db.rollback()
        raise _errore_ricetta(e) from e
    if staccati is None:
        raise HTTPException(status_code=404, detail=f"Nessun piatto con id {id}.")
    return {"status": "updated", "pasti_staccati": staccati}


@router.delete("/elimina-piatto/{id}")
def elimina_piatto(id: int, db: Session = Depends(get_db)) -> dict[str, str | int]:
    """Elimina un piatto, anche se usato in menu salvati.

    Prima un piatto usato nello storico non era cancellabile (409, per la
    foreign key pasti_salvati.piatto_id senza ON DELETE). Ora i pasti che lo
    usano vengono prima staccati e conservano nome e proteina: lo storico non
    perde nulla e il vincolo non scatta.
    """
    staccati = src.service.elimina_piatto(db, id)
    if staccati is None:
        raise HTTPException(status_code=404, detail=f"Nessun piatto con id {id}.")
    return {"status": "deleted", "pasti_staccati": staccati}


# Limite al numero di righe per richiesta: dall'interfaccia se ne inseriscono
# poche alla volta, e un tetto impedisce che un body enorme tenga occupata una
# transazione (e la memoria) per un tempo arbitrario.
MAX_PIATTI_PER_BATCH = 100


@router.post("/aggiungi-piatti")
def aggiungi_piatti(
    piatti: Annotated[list[PiattoCreate], Body(min_length=1, max_length=MAX_PIATTI_PER_BATCH)],
    db: Session = Depends(get_db),
) -> dict[str, str | int | list[int]]:
    """Inserisce piu' piatti in una sola transazione: tutti o nessuno.

    - riga non valida: 422 di Pydantic, con l'indice della riga in "loc";
    - (nome, proteina) ripetuto nel batch o gia' in archivio: 409 con gli
      indici delle righe in conflitto, cosi' il frontend le evidenzia;
    - ricetta in conflitto con il catalogo: 409 con "ingredienti".

    "ids" sono gli id assegnati, nell'ordine delle righe.
    """
    try:
        ids = src.service.aggiungi_piatti(db, piatti)
    except src.service.PiattiDuplicati as e:
        raise HTTPException(
            status_code=409,
            detail={"messaggio": "Alcuni piatti esistono gia' o sono ripetuti.",
                    "righe": e.indici},
        ) from e
    except RicettaNonValida as e:
        db.rollback()
        raise _errore_ricetta(e) from e
    except SQLAlchemyError as e:
        db.rollback()
        raise HTTPException(status_code=500, detail="Errore nel salvataggio dei piatti") from e
    return {"status": "success", "inseriti": len(ids), "ids": ids}


# --- Storico dei menu salvati -------------------------------------------------
# La settimana e' identificata dalla data del suo lunedi' e non dall'id interno:
# e' unica nel database (data_inizio e' UNIQUE), si legge in un URL e permette
# al frontend di linkare una settimana senza conoscere gli id.

@router.get("/settimane")
def elenco_settimane(db: Session = Depends(get_db)) -> list[SettimanaRiepilogo]:
    return src.service.elenca_settimane(db)


@router.get("/settimane/{data_inizio}")
def dettaglio_settimana(data_inizio: date, db: Session = Depends(get_db)) -> Risposta:
    risposta = src.service.leggi_settimana(db, data_inizio)
    if risposta is None:
        raise HTTPException(status_code=404, detail=f"Nessun menu salvato per il {data_inizio}.")
    return risposta


@router.delete("/settimane/{data_inizio}")
def elimina_settimana(data_inizio: date, db: Session = Depends(get_db)) -> dict[str, str]:
    if not src.service.elimina_settimana(db, data_inizio):
        raise HTTPException(status_code=404, detail=f"Nessun menu salvato per il {data_inizio}.")
    return {"status": "deleted"}


# --- Ingredienti, ricette e lista della spesa ----------------------------------

@router.get("/ingredienti")
def catalogo_ingredienti(db: Session = Depends(get_db)) -> list[Ingrediente]:
    """Il catalogo, da cui l'interfaccia propone gli ingredienti gia' esistenti."""
    return elenca_ingredienti(db)


@router.put("/ingredienti/{id}")
def modifica_ingrediente_catalogo(id: int, dati: IngredienteDati,
                                  db: Session = Depends(get_db)) -> dict[str, str]:
    """Rinomina o corregge un ingrediente: vale per tutte le ricette che lo usano.

    409 se il nome appartiene a un altro ingrediente (vanno uniti, non resi
    omonimi: e' il nome a identificarli nelle ricette inviate dai form), o se
    si toglie "dispensa" e qualche ricetta non ha la quantita'.
    """
    try:
        trovato = modifica_ingrediente(db, id, dati)
    except (IngredienteDuplicato, QuantitaMancanti) as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    if not trovato:
        raise HTTPException(status_code=404, detail=f"Nessun ingrediente con id {id}.")
    return {"status": "updated"}


@router.delete("/ingredienti/{id}")
def elimina_ingrediente_catalogo(id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    """Elimina un ingrediente non usato da nessuna ricetta (409 se usato)."""
    try:
        trovato = elimina_ingrediente(db, id)
    except IngredienteInUso as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if not trovato:
        raise HTTPException(status_code=404, detail=f"Nessun ingrediente con id {id}.")
    return {"status": "deleted"}


@router.post("/ingredienti/{id}/unisci/{destinazione}")
def unisci_ingrediente(id: int, destinazione: int,
                       db: Session = Depends(get_db)) -> dict[str, str | int]:
    """Riunisce l'ingrediente `id` in `destinazione` e lo elimina.

    Tutte le ricette passano a `destinazione`; se una le aveva entrambe le
    quantita' si sommano. 409 se le unita' sono diverse, o se una ricetta
    resterebbe senza quantita' per un ingrediente non di dispensa.
    """
    if id == destinazione:
        raise HTTPException(status_code=422, detail="Un ingrediente non si unisce a se stesso.")
    try:
        spostate = unisci_ingredienti(db, id, destinazione)
    except (UnitaDiverse, QuantitaMancanti) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if spostate is None:
        raise HTTPException(status_code=404, detail="Ingrediente inesistente.")
    return {"status": "merged", "righe_spostate": spostate}


@router.get("/ricette")
def ricette(db: Session = Depends(get_db)) -> dict[int, list[RigaIngrediente]]:
    """Le ricette di tutti i piatti d'archivio, in una chiamata: {id_piatto: righe}.

    Endpoint a parte e non un campo di /menu/elenco-piatti: quell'endpoint e'
    la smoke test dei due laboratori, e la sua forma non cambia.
    """
    return ricette_dei_piatti(db)


def _non_salvata(data_inizio: date) -> HTTPException:
    return HTTPException(status_code=404, detail=f"Nessun menu salvato per il {data_inizio}.")


@router.get("/settimane/{data_inizio}/lista-spesa")
def lista_spesa(data_inizio: date, db: Session = Depends(get_db)) -> ListaSpesa:
    """La lista salvata, cosi' com'era: leggerla non ricalcola nulla."""
    lista = leggi_lista(db, data_inizio)
    if lista is None:
        raise HTTPException(status_code=404,
                            detail=f"Nessuna lista della spesa per il {data_inizio}.")
    return lista


@router.post("/settimane/{data_inizio}/lista-spesa")
def crea_lista_spesa(data_inizio: date, db: Session = Depends(get_db)) -> ListaSpesa:
    """Crea (o ricrea) la lista dal menu salvato.

    Serve alle settimane salvate prima della 1.2.0: per le altre la lista
    nasce gia' con POST /menu/salva.
    """
    lista = src.service.crea_lista_da_salvata(db, data_inizio)
    if lista is None:
        raise _non_salvata(data_inizio)
    return lista
