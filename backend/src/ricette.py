"""Catalogo degli ingredienti e ricette di piatti e pasti salvati.

Le funzioni ricevono la sessione e NON fanno commit: scrivono dentro la
transazione di chi le chiama (il salvataggio di un piatto o di un menu), cosi'
piatto e ricetta entrano insieme o non entra nessuno dei due.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from src.database import IngredienteDB, IngredientePastoDB, IngredientePiattoDB
from src.enums import Unita
from src.ingredienti import Ingrediente, IngredienteDati, RigaIngrediente, chiave_ingrediente

# Una riga di ricetta nel database: piatto_ingredienti o pasto_ingredienti.
RigaDB = IngredientePiattoDB | IngredientePastoDB


class RicettaNonValida(Exception):
    """Una o piu' righe non sono compatibili con il catalogo.

    `righe` sono gli indici nella ricetta inviata, per evidenziarle nel form.
    `piatto` e' l'indice del piatto quando se ne inseriscono piu' d'uno
    insieme: senza, chi riceve l'errore non saprebbe di quale ricetta si parla.
    """

    def __init__(self, messaggio: str, righe: list[int]) -> None:
        super().__init__(messaggio)
        self.messaggio = messaggio
        self.righe = righe
        self.piatto: int | None = None


def _conteggi(db: Session, modello: type[RigaDB]) -> dict[int, int]:
    """Quante righe di ricetta usano ogni ingrediente, in una query (GROUP BY)."""
    righe = (db.query(modello.ingrediente_id, func.count(modello.id))
             .group_by(modello.ingrediente_id).all())
    return dict(righe)


def elenca_ingredienti(db: Session) -> list[Ingrediente]:
    piatti = _conteggi(db, IngredientePiattoDB)
    pasti = _conteggi(db, IngredientePastoDB)
    return [
        Ingrediente(id=v.id, nome=v.nome, unita=Unita(v.unita), dispensa=v.dispensa,
                    piatti=piatti.get(v.id, 0), pasti=pasti.get(v.id, 0))
        for v in db.query(IngredienteDB).order_by(IngredienteDB.nome).all()
    ]


def _problema(riga: RigaIngrediente, voce: IngredienteDB) -> str | None:
    """Perche' una riga non si accorda con l'ingrediente gia' in catalogo, o None."""
    if voce.unita != riga.unita.value:
        return f"\"{voce.nome}\" e' in {voce.unita}, non in {riga.unita.value}"
    if riga.quantita is None and not voce.dispensa:
        return f"manca la quantita' di \"{voce.nome}\" (non e' un ingrediente di dispensa)"
    return None


def _risolvi(db: Session, righe: list[RigaIngrediente]) -> list[IngredienteDB]:
    """Trova nel catalogo l'ingrediente di ogni riga, creando quelli nuovi.

    Un ingrediente gia' presente porta con se' unita' e dispensa del catalogo:
    un'unita' diversa e' un errore (non si convertono grammi in millilitri),
    perche' e' l'unita' unica a permettere la somma nella lista.

    Il catalogo si carica intero: sono al piu' qualche centinaio di righe, e
    il confronto per nome normalizzato si fa in Python, identico su MySQL e
    SQLite.
    """
    catalogo = {chiave_ingrediente(v.nome): v for v in db.query(IngredienteDB).all()}
    trovati: list[IngredienteDB] = []
    problemi: list[tuple[int, str]] = []
    for indice, riga in enumerate(righe):
        voce = catalogo.get(chiave_ingrediente(riga.nome))
        if voce is None:
            voce = IngredienteDB(nome=riga.nome, unita=riga.unita.value, dispensa=riga.dispensa)
            db.add(voce)
            catalogo[chiave_ingrediente(riga.nome)] = voce
        else:
            problema = _problema(riga, voce)
            if problema is not None:
                problemi.append((indice, problema))
        trovati.append(voce)

    if problemi:
        raise RicettaNonValida("; ".join(p for _, p in problemi), [i for i, _ in problemi])
    db.flush()  # assegna l'id agli ingredienti appena creati
    return trovati


def _scrivi(db: Session, modello: type[RigaDB], colonna: str, genitore_id: int,
            righe: list[RigaIngrediente]) -> None:
    """Sostituisce la ricetta di un genitore: cancella le righe vecchie, scrive le nuove.

    Sostituire tutto invece di confrontare riga per riga: per ricette di poche
    righe e' molto piu' semplice e non lascia casi a meta'.
    """
    voci = _risolvi(db, righe)
    db.query(modello).filter(getattr(modello, colonna) == genitore_id).delete(
        synchronize_session=False)
    db.add_all([
        modello(**{colonna: genitore_id}, ingrediente_id=voce.id, quantita=riga.quantita)
        for riga, voce in zip(righe, voci, strict=True)
    ])


def salva_ricetta_piatto(db: Session, piatto_id: int, righe: list[RigaIngrediente]) -> None:
    _scrivi(db, IngredientePiattoDB, "piatto_id", piatto_id, righe)


def salva_ricetta_pasto(db: Session, pasto_id: int, righe: list[RigaIngrediente]) -> None:
    _scrivi(db, IngredientePastoDB, "pasto_id", pasto_id, righe)


def _riga(voce: RigaDB) -> RigaIngrediente:
    """Una riga del database come RigaIngrediente.

    Senza quantita' vale come dispensa, qualunque cosa dica il catalogo. Fino
    alla 1.3.0 si poteva togliere "dispensa" a un ingrediente usato senza
    quantita': RigaIngrediente rifiuta quella combinazione, e una sola riga
    cosi' faceva rispondere 500 a TUTTE le ricette. Chi scrive e' severo
    (QuantitaMancanti), chi legge tollera i dati gia' presenti.
    """
    ingrediente = voce.ingrediente
    return RigaIngrediente(nome=ingrediente.nome, unita=Unita(ingrediente.unita),
                           quantita=voce.quantita,
                           dispensa=ingrediente.dispensa or voce.quantita is None)


def _leggi(db: Session, modello: type[RigaDB], colonna: str,
           ids: set[int] | None) -> dict[int, list[RigaIngrediente]]:
    """Ricette di piu' genitori in UNA query: {genitore_id: [righe]}.

    Una query per piatto, con 14-28 piatti in un menu, sarebbero 28 viaggi al
    database per una sola lista. Ordine per id = ordine di inserimento, cioe'
    quello in cui l'utente ha scritto la ricetta.
    """
    # joinedload: l'ingrediente arriva nella stessa query (JOIN). Senza, ogni
    # voce.ingrediente farebbe una SELECT in piu' al primo accesso.
    query = db.query(modello).options(joinedload(modello.ingrediente))
    if ids is not None:
        if not ids:
            return {}
        query = query.filter(getattr(modello, colonna).in_(ids))
    ricette: dict[int, list[RigaIngrediente]] = {}
    for voce in query.order_by(modello.id).all():
        ricette.setdefault(getattr(voce, colonna), []).append(_riga(voce))
    return ricette


def ricette_dei_piatti(db: Session,
                       ids: set[int] | None = None) -> dict[int, list[RigaIngrediente]]:
    """Ricette dei piatti d'archivio; ids=None = tutte (pagina dell'archivio)."""
    return _leggi(db, IngredientePiattoDB, "piatto_id", ids)


def ricette_dei_pasti(db: Session, ids: set[int]) -> dict[int, list[RigaIngrediente]]:
    return _leggi(db, IngredientePastoDB, "pasto_id", ids)


def copia_ricetta_nei_pasti(db: Session, piatto_id: int, pasti_ids: list[int]) -> None:
    """Copia la ricetta di un piatto nei pasti salvati che si stanno staccando da lui.

    Copiando gli id degli ingredienti (non i nomi) il catalogo resta unico, e
    una lista ricreata dopo il distacco somma ancora "pasta" con "pasta".
    """
    ricetta = db.query(IngredientePiattoDB).filter(
        IngredientePiattoDB.piatto_id == piatto_id).order_by(IngredientePiattoDB.id).all()
    db.add_all([
        IngredientePastoDB(pasto_id=pasto_id, ingrediente_id=r.ingrediente_id,
                           quantita=r.quantita)
        for pasto_id in pasti_ids for r in ricetta
    ])


# --- Manutenzione del catalogo (pagina Ingredienti) -----------------------------
# Correggere il catalogo cambia le RICETTE (di piatti e pasti salvati) ma non
# le liste della spesa gia' salvate: quelle sono fotografie.

class IngredienteDuplicato(Exception):
    """Il nome scelto appartiene gia' a un altro ingrediente: va unito, non rinominato."""


class IngredienteInUso(Exception):
    """Un ingrediente usato in qualche ricetta non si elimina: lo si unisce a un altro."""


class UnitaDiverse(Exception):
    """Unire grammi e pezzi darebbe quantita' senza senso."""


class QuantitaMancanti(Exception):
    """Alcune ricette resterebbero senza quantita' per un ingrediente non di dispensa."""

    def __init__(self, nome: str, piatti: int, pasti: int) -> None:
        super().__init__(
            f"\"{nome}\" e' senza quantita' nelle ricette di {piatti} piatti e {pasti} pasti "
            "salvati, e solo un ingrediente di dispensa puo' esserlo: scrivi prima le quantita'.")


def _righe_senza_quantita(db: Session, modello: type[RigaDB], colonna: str,
                          ingrediente_id: int, verso_id: int | None = None) -> int:
    """Quante ricette usano l'ingrediente senza dirne la quantita'.

    Con `verso_id` (unione) non contano le ricette che hanno gia' una quantita'
    per l'ingrediente di destinazione: li' _sposta() tiene quella.
    """
    query = db.query(modello).filter(modello.ingrediente_id == ingrediente_id,
                                     modello.quantita.is_(None))
    if verso_id is not None:
        genitore = getattr(modello, colonna)
        coperte = select(genitore).where(modello.ingrediente_id == verso_id,
                                         modello.quantita.is_not(None))
        query = query.filter(genitore.not_in(coperte))
    return query.count()


def _verifica_quantita(db: Session, voce: IngredienteDB, verso_id: int | None = None) -> None:
    """Solleva QuantitaMancanti se `voce` ha ricette senza quantita'. Prima di scrivere."""
    piatti = _righe_senza_quantita(db, IngredientePiattoDB, "piatto_id", voce.id, verso_id)
    pasti = _righe_senza_quantita(db, IngredientePastoDB, "pasto_id", voce.id, verso_id)
    if piatti or pasti:
        raise QuantitaMancanti(voce.nome, piatti, pasti)


def modifica_ingrediente(db: Session, ingrediente_id: int, dati: IngredienteDati) -> bool:
    """Rinomina o corregge unita' e dispensa. False se l'ingrediente non esiste.

    Cambiare l'unita' lascia gli stessi numeri nelle ricette (100 g -> 100 ml):
    serve a correggere un'unita' sbagliata, ed e' il frontend ad avvisare.

    Togliere "dispensa" richiede che le ricette abbiano gia' le quantita'
    (QuantitaMancanti). Si controlla solo il passaggio da si' a no: un
    ingrediente gia' in quello stato si deve poter ancora correggere.
    """
    voce = db.get(IngredienteDB, ingrediente_id)
    if voce is None:
        return False
    chiave = chiave_ingrediente(dati.nome)
    altri = db.query(IngredienteDB.nome).filter(IngredienteDB.id != ingrediente_id).all()
    if any(chiave_ingrediente(nome) == chiave for (nome,) in altri):
        raise IngredienteDuplicato(
            f"Esiste gia' un ingrediente \"{dati.nome}\": per riunirli usa \"Unisci\".")
    if voce.dispensa and not dati.dispensa:
        _verifica_quantita(db, voce)
    voce.nome = dati.nome
    voce.unita = dati.unita.value
    voce.dispensa = dati.dispensa
    db.commit()
    return True


def elimina_ingrediente(db: Session, ingrediente_id: int) -> bool:
    """Elimina un ingrediente NON usato. False se non esiste; IngredienteInUso se usato."""
    voce = db.get(IngredienteDB, ingrediente_id)
    if voce is None:
        return False
    piatti = _conteggi(db, IngredientePiattoDB).get(ingrediente_id, 0)
    pasti = _conteggi(db, IngredientePastoDB).get(ingrediente_id, 0)
    if piatti or pasti:
        raise IngredienteInUso(
            f"\"{voce.nome}\" e' usato in {piatti} piatti e {pasti} pasti salvati: "
            "uniscilo prima a un altro ingrediente.")
    db.delete(voce)
    db.commit()
    return True


def _sposta(db: Session, modello: type[RigaDB], colonna: str,
            da: int, verso: int) -> int:
    """Fa puntare a `verso` le righe di ricetta di `da`. Restituisce quante.

    Se una ricetta ha gia' entrambi gli ingredienti, le quantita' si sommano
    in un'unica riga (il vincolo UNIQUE ne ammette una sola per ricetta).
    """
    spostate = 0
    for riga in db.query(modello).filter(modello.ingrediente_id == da).all():
        genitore = getattr(riga, colonna)
        gemella = db.query(modello).filter(getattr(modello, colonna) == genitore,
                                           modello.ingrediente_id == verso).first()
        if gemella is None:
            riga.ingrediente_id = verso
        else:
            if gemella.quantita is not None and riga.quantita is not None:
                gemella.quantita += riga.quantita
            elif gemella.quantita is None:
                gemella.quantita = riga.quantita
            db.delete(riga)
        spostate += 1
    return spostate


def unisci_ingredienti(db: Session, da_id: int, verso_id: int) -> int | None:
    """Riunisce `da` in `verso` ed elimina `da`. None se uno dei due non esiste.

    E' il rimedio ai doppioni da errore di battitura ("pomodoro" e
    "pomodori"): tutte le ricette passano all'ingrediente che resta.
    """
    da = db.get(IngredienteDB, da_id)
    verso = db.get(IngredienteDB, verso_id)
    if da is None or verso is None:
        return None
    if da.unita != verso.unita:
        raise UnitaDiverse(
            f"\"{da.nome}\" e' in {da.unita} e \"{verso.nome}\" in {verso.unita}: "
            "correggi prima l'unita' di uno dei due.")
    if not verso.dispensa:
        _verifica_quantita(db, da, verso_id)
    spostate = (_sposta(db, IngredientePiattoDB, "piatto_id", da_id, verso_id)
                + _sposta(db, IngredientePastoDB, "pasto_id", da_id, verso_id))
    # Il flush manda gli UPDATE delle ricette prima della DELETE: altrimenti la
    # foreign key verso l'ingrediente da eliminare scatterebbe.
    db.flush()
    db.delete(da)
    db.commit()
    return spostate
