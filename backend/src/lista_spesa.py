"""Lista della spesa: calcolo dal menu, salvataggio e lettura.

Il calcolo vero e proprio e' componi_lista(), una funzione PURA (niente
database, niente caso): riceve le "occorrenze" (un piatto, a un pasto, per
tante persone) e restituisce le tre sezioni. Si verifica con test
deterministici, come abbina_contorni() per i contorni. Il resto del modulo
traduce fra il database e quella funzione.
"""
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from src.costanti import GIORNI, ID_SEGNAPOSTO, MOMENTI
from src.database import ListaSpesaDB, SettimanaDB, VoceListaDB
from src.enums import Unita
from src.ingredienti import (
    ContenutoLista,
    ListaSpesa,
    PastoSenzaIngredienti,
    RigaIngrediente,
    VoceLista,
    chiave_ingrediente,
)
from src.ricette import ricette_dei_piatti
from src.risposta_menu import Risposta

# Valori della colonna voci_lista_spesa.sezione.
COMPRARE = "comprare"
DISPENSA = "dispensa"
SENZA_INGREDIENTI = "senza_ingredienti"


@dataclass(frozen=True)
class Occorrenza:
    """Un piatto in un pasto del menu, per un certo numero di persone.

    `ricetta` vuota = piatto senza ingredienti (pasto scritto a mano senza
    ricetta, segnaposto "Manca ...", piatto d'archivio non ancora compilato).
    """

    nome_piatto: str
    persone: int
    ricetta: list[RigaIngrediente]


def componi_lista(occorrenze: list[Occorrenza]) -> ContenutoLista:
    """Somma le ricette di tutto il menu in una lista della spesa.

    - Ogni quantita' (per una persona) e' moltiplicata per le persone del pasto.
    - Gli ingredienti si sommano per (nome normalizzato, unita'): "Pasta" e
      "pasta" sono una voce sola. Lo stesso nome con due unita' diverse resta
      in due voci, perche' grammi e pezzi non si sommano.
    - Gli ingredienti di dispensa compaiono una volta, senza quantita'.
    - I piatti senza ricetta diventano voci uniche con le porzioni sommate.
    - Un pasto a 0 persone non entra nella lista.

    Gli avanzi non hanno bisogno di casi speciali: un piatto cucinato una
    volta e mangiato in due pasti compare in due occorrenze, e le porzioni di
    entrambe vanno comprate.
    """
    comprare: dict[tuple[str, Unita], VoceLista] = {}
    dispensa: dict[str, str] = {}
    senza: dict[str, PastoSenzaIngredienti] = {}

    for occ in occorrenze:
        if occ.persone <= 0:
            continue
        if not occ.ricetta:
            chiave = chiave_ingrediente(occ.nome_piatto)
            voce = senza.setdefault(chiave, PastoSenzaIngredienti(nome=occ.nome_piatto,
                                                                   porzioni=0))
            voce.porzioni += occ.persone
            continue
        for riga in occ.ricetta:
            if riga.dispensa or riga.quantita is None:
                dispensa.setdefault(chiave_ingrediente(riga.nome), riga.nome)
                continue
            chiave_voce = (chiave_ingrediente(riga.nome), riga.unita)
            voce_lista = comprare.setdefault(
                chiave_voce, VoceLista(nome=riga.nome, quantita=0, unita=riga.unita))
            voce_lista.quantita += riga.quantita * occ.persone

    # Arrotondamento solo alla fine: le somme di float (0.1 + 0.2) lasciano
    # code come 0.30000000000000004 che non hanno senso in una lista.
    for voce_lista in comprare.values():
        voce_lista.quantita = round(voce_lista.quantita, 2)

    return ContenutoLista(
        comprare=sorted(comprare.values(), key=lambda v: (v.nome.casefold(), v.unita.value)),
        dispensa=sorted(dispensa.values(), key=str.casefold),
        senza_ingredienti=sorted(senza.values(), key=lambda v: v.nome.casefold()),
    )


def occorrenze(db: Session, risposta: Risposta) -> list[Occorrenza]:
    """Traduce un menu (la forma Risposta) nelle occorrenze per componi_lista().

    Le ricette dei piatti d'archivio arrivano dal database, tutte in una
    query; quelle dei pasti fuori archivio (id sentinella) viaggiano nel menu
    stesso, nel campo `ingredienti`.
    """
    presenze = {(p.giorno, p.momento): p.persone for p in risposta.presenze}
    pasti = [(g, m, piatto) for g in GIORNI for m in MOMENTI
             for piatto in getattr(getattr(risposta.tabella, g), m)]
    ricette = ricette_dei_piatti(db, {p.id for _, _, p in pasti if p.id != ID_SEGNAPOSTO})

    risultato: list[Occorrenza] = []
    for giorno, momento, piatto in pasti:
        if piatto.id == ID_SEGNAPOSTO:
            ricetta = piatto.ingredienti or []
        else:
            ricetta = ricette.get(piatto.id, [])
        persone = presenze.get((giorno, momento), risposta.persone)
        risultato.append(Occorrenza(nome_piatto=piatto.nome, persone=persone, ricetta=ricetta))
    return risultato


def _voci_db(contenuto: ContenutoLista) -> list[VoceListaDB]:
    voci = [VoceListaDB(sezione=COMPRARE, nome=v.nome, quantita=v.quantita,
                        unita=v.unita.value) for v in contenuto.comprare]
    voci += [VoceListaDB(sezione=DISPENSA, nome=nome) for nome in contenuto.dispensa]
    voci += [VoceListaDB(sezione=SENZA_INGREDIENTI, nome=v.nome, quantita=v.porzioni)
             for v in contenuto.senza_ingredienti]
    for posizione, voce in enumerate(voci):
        voce.posizione = posizione
    return voci


def salva_lista(db: Session, settimana: SettimanaDB, contenuto: ContenutoLista) -> None:
    """Scrive (o riscrive) la lista della settimana. Non fa commit: lo fa chi chiama.

    La lista vecchia si cancella con le sue voci (ON DELETE CASCADE) e se ne
    crea una nuova: la regola e' "una lista = l'ultimo menu salvato".
    """
    db.query(ListaSpesaDB).filter(ListaSpesaDB.settimana_id == settimana.id).delete(
        synchronize_session=False)
    # Il flush manda la DELETE prima della INSERT: altrimenti il vincolo
    # UNIQUE su settimana_id vedrebbe per un istante due liste.
    db.flush()
    # UTC senza fuso nel database: DateTime di MySQL non lo conserverebbe.
    lista = ListaSpesaDB(settimana_id=settimana.id,
                         creata_il=datetime.now(UTC).replace(tzinfo=None))
    db.add(lista)
    db.flush()
    voci = _voci_db(contenuto)
    for voce in voci:
        voce.lista_id = lista.id
    db.add_all(voci)


def leggi_lista(db: Session, data_inizio: date) -> ListaSpesa | None:
    lista = (db.query(ListaSpesaDB).join(SettimanaDB, ListaSpesaDB.settimana_id == SettimanaDB.id)
             .filter(SettimanaDB.data_inizio == data_inizio).first())
    if lista is None:
        return None
    voci = (db.query(VoceListaDB).filter(VoceListaDB.lista_id == lista.id)
            .order_by(VoceListaDB.posizione).all())
    return ListaSpesa(
        data_inizio=data_inizio,
        # Si riattacca il fuso UTC: nel JSON diventa "+00:00", e il browser
        # la mostra nell'ora locale di chi guarda.
        creata_il=lista.creata_il.replace(tzinfo=UTC),
        comprare=[VoceLista(nome=v.nome, quantita=v.quantita or 0, unita=Unita(v.unita))
                  for v in voci if v.sezione == COMPRARE],
        dispensa=[v.nome for v in voci if v.sezione == DISPENSA],
        senza_ingredienti=[PastoSenzaIngredienti(nome=v.nome, porzioni=int(v.quantita or 0))
                           for v in voci if v.sezione == SENZA_INGREDIENTI],
    )
