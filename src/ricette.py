"""Catalogo degli ingredienti e ricette di piatti e pasti salvati.

Le funzioni ricevono la sessione e NON fanno commit: scrivono dentro la
transazione di chi le chiama (il salvataggio di un piatto o di un menu), cosi'
piatto e ricetta entrano insieme o non entra nessuno dei due.
"""
from sqlalchemy.orm import Session, joinedload

from src.database import IngredienteDB, IngredientePastoDB, IngredientePiattoDB
from src.enums import Unita
from src.ingredienti import Ingrediente, RigaIngrediente, chiave_ingrediente

# Una riga di ricetta nel database: piatto_ingredienti o pasto_ingredienti.
RigaDB = IngredientePiattoDB | IngredientePastoDB


class RicettaNonValida(Exception):
    """Una o piu' righe non sono compatibili con il catalogo.

    `righe` sono gli indici nella ricetta inviata, per evidenziarle nel form.
    """

    def __init__(self, messaggio: str, righe: list[int]) -> None:
        super().__init__(messaggio)
        self.messaggio = messaggio
        self.righe = righe


def elenca_ingredienti(db: Session) -> list[Ingrediente]:
    righe = db.query(IngredienteDB).order_by(IngredienteDB.nome).all()
    return [Ingrediente.model_validate(r) for r in righe]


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
    ingrediente = voce.ingrediente
    return RigaIngrediente(nome=ingrediente.nome, unita=Unita(ingrediente.unita),
                           quantita=voce.quantita, dispensa=ingrediente.dispensa)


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
