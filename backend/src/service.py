import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.costanti import GIORNI, ID_SEGNAPOSTO, MOMENTI, PERSONE_DEFAULT
from src.database import MacroDB, PastoSalvatoDB, PiattoDB, SettimanaDB
from src.enums import Giorni_settimana, Proteina, Ruolo, Stagione, Tipologia, valore_enum
from src.ingredienti import ListaSpesa, RigaIngrediente
from src.lista_spesa import componi_lista, leggi_lista, occorrenze, salva_lista
from src.piatto import Piatto, PiattoCreate, PiattoNelMenu
from src.ricette import (
    RicettaNonValida,
    copia_ricetta_nei_pasti,
    ricette_dei_pasti,
    salva_ricetta_pasto,
    salva_ricetta_piatto,
)
from src.richiesta_menu import Richiesta
from src.risposta_menu import (
    Pasti,
    Pasti_settimana,
    PresenzaSlot,
    Risposta,
    SettimanaRiepilogo,
)

# GIORNI, MOMENTI e ID_SEGNAPOSTO stanno in src/costanti.py (vedi il perche'
# la'); importati qui restano raggiungibili come src.service.GIORNI ecc.
__all__ = ["GIORNI", "ID_SEGNAPOSTO", "MOMENTI", "RicettaNonValida"]


def stagione_compatibile(stagione: str | None, richieste: list[str]) -> bool:
    """Dice se un piatto della stagione data puo' entrare nel menu richiesto.

    Le stagioni richieste sono una scelta multipla dell'utente, "generico"
    compreso: il frontend lo propone gia' selezionato, ma si puo' togliere.
    Nessuna richiesta = nessun filtro.

    Un piatto senza stagione (colonna NULL) conta come "generico": e' il
    default di PiattoBase, e una colonna vuota non e' un motivo per renderlo
    introvabile.
    """
    if not richieste:
        return True
    return (stagione or Stagione.GENERICO.value) in richieste


def _segnaposto(nome: str, proteina: str | None = None) -> Piatto:
    return Piatto(id=ID_SEGNAPOSTO, nome=nome, proteina=proteina, tempo=0, adatto_al_lavoro=False)


def giorni_dal(data_inizio: date) -> list[str]:
    """I sette giorni nell'ordine della settimana che parte da data_inizio.

    La settimana puo' cominciare in qualunque giorno (es. da mercoledi' a
    martedi'): le chiavi della tabella restano i nomi dei giorni, cambia solo
    l'ordine. weekday() conta da lunedi' = 0, come GIORNI.
    """
    inizio = data_inizio.weekday()
    return GIORNI[inizio:] + GIORNI[:inizio]


def _giorno_inizio(data_inizio: date) -> Giorni_settimana:
    return list(Giorni_settimana)[data_inizio.weekday()]


# Usate solo se la tabella `macro` e' vuota: senza frequenze vanno bene tutte.
PROTEINE_SENZA_MACRO: list[str] = [p.value for p in Proteina]


def genera_pool_proteine_dinamico(frequenza: dict[str, int], ammesse: set[str],
                                  totale_target: int) -> list[str]:
    """Una proteina per ogni pasto da riempire, secondo le frequenze residue.

    Se le frequenze non bastano si completa a caso fra le `ammesse`, quelle che
    l'utente vuole almeno una volta. Non si guarda `frequenza`: li' lo zero puo'
    anche voler dire "gia' coperta dai pasti bloccati". Senza proteine ammesse
    il pool resta vuoto.
    """
    pool = [prot for prot, qta in frequenza.items() for _ in range(qta)]
    completamento = sorted(ammesse) if frequenza else PROTEINE_SENZA_MACRO
    while completamento and len(pool) < totale_target:
        pool.append(random.choice(completamento))

    random.shuffle(pool)
    return pool[:totale_target]


# Chiave di uno slot del menu: "lunedi_pranzo". Stessa convenzione usata
# dal frontend per i pasti bloccati.
Slot = str


def slot_in_ordine(giorni_nomi: list[str]) -> list[Slot]:
    """I 14 slot in ordine di tempo: lunedi' pranzo, lunedi' cena, martedi' pranzo..."""
    return [f"{g}_{m}" for g in giorni_nomi for m in MOMENTI]


def vuole_contorno(piatto: Piatto) -> bool:
    """Primi e secondi si accompagnano a un contorno; il piatto unico no.

    Un primo o secondo con la spunta a False non lo riceve (None = si').

    I segnaposto "Manca ..." e i pasti scritti a mano (id sentinella) non lo
    ricevono in automatico: non sappiamo che piatto sono. L'utente puo'
    comunque aggiungere un contorno a mano.
    """
    return (piatto.id != ID_SEGNAPOSTO
            and piatto.vuole_contorno is not False
            and valore_enum(piatto.tipologia) in (Tipologia.PRIMO.value, Tipologia.SECONDO.value))


def abbina_contorni(ordine: list[Slot], bisogno: set[Slot],
                    legami: list[tuple[Slot, Slot]]) -> list[tuple[Slot, ...]]:
    """Raggruppa a coppie gli slot che hanno bisogno di un contorno.

    Un contorno si prepara una volta e si mangia due volte: ogni gruppo
    ricevera' lo stesso contorno. Funzione pura (niente caso, niente
    database), per poterla verificare in modo deterministico.

    1. Prima gli avanzi: se una pietanza e' ripetuta in due slot (legami), il
       contorno la segue.
    2. Poi, in ordine di tempo, ogni slot libero cerca un compagno vicino: lo
       slot subito dopo (stesso giorno pranzo+cena, oppure cena + pranzo del
       giorno dopo), altrimenti due slot dopo (stesso momento il giorno
       dopo: pranzo+pranzo o cena+cena).
    3. Senza compagno il contorno resta singolo. Mai piu' di due slot per
       gruppo: oltre, si ripeterebbe troppo lo stesso contorno.
    """
    gruppi: list[tuple[Slot, ...]] = []
    assegnati: set[Slot] = set()
    for a, b in legami:
        if {a, b} <= bisogno and not {a, b} & assegnati:
            gruppi.append((a, b))
            assegnati |= {a, b}

    for i, slot in enumerate(ordine):
        if slot not in bisogno or slot in assegnati:
            continue
        assegnati.add(slot)
        vicini = [ordine[j] for j in (i + 1, i + 2) if j < len(ordine)]
        compagno = next((v for v in vicini if v in bisogno and v not in assegnati), None)
        if compagno is None:
            gruppi.append((slot,))
        else:
            gruppi.append((slot, compagno))
            assegnati.add(compagno)
    return gruppi


def scegli_contorni(gruppi: list[tuple[Slot, ...]], contorni: list[PiattoDB],
                    tempo_massimo: int, pranzi_lavoro: set[Slot],
                    bloccati: Iterable[Piatto] = ()) -> dict[Slot, Piatto]:
    """Assegna un contorno a ogni gruppo, diverso da gruppo a gruppo finche' possibile.

    I contorni `bloccati` dall'utente contano come gia' usati: riproporli in
    un altro gruppo li porterebbe oltre le due volte.

    Filtri: tempo (applicato al contorno da solo, separato da quello della
    pietanza) e "adatto al lavoro" se il gruppo contiene un pranzo
    lavorativo. La stagione NON si applica ai contorni: nel dataset sono tutti
    "generico", e togliendo "generico" non ne resterebbe nessuno.
    """
    risultato: dict[Slot, Piatto] = {}
    usati = {_chiave_nome(c.nome) for c in bloccati}
    for gruppo in gruppi:
        al_lavoro = bool(set(gruppo) & pranzi_lavoro)
        adatti = [c for c in contorni
                  if c.tempo <= tempo_massimo and (not al_lavoro or c.adatto_al_lavoro)]
        if not adatti:
            scelto = _segnaposto("Manca contorno")
        else:
            # Varieta': prima i contorni non ancora usati in questa settimana.
            nuovi = [c for c in adatti if _chiave_nome(c.nome) not in usati] or adatti
            contorno_db = random.choice(nuovi)
            usati.add(_chiave_nome(contorno_db.nome))
            scelto = Piatto.model_validate(contorno_db)
        for slot in gruppo:
            risultato[slot] = scelto
    return risultato


def _chiave_nome(nome: str) -> str:
    """Il nome con cui si riconosce un piatto gia' usato nella settimana.

    Il nome e non l'id: "Polpettone" di uova e di carne sono due righe
    dell'archivio, ma nella stessa settimana sembrano lo stesso piatto. Vale
    anche per i pasti scritti a mano, che hanno tutti lo stesso id sentinella.
    """
    return nome.strip().casefold()


@dataclass
class SceltaPietanze:
    """Sceglie le pietanze una alla volta, ricordando quelle gia' nel menu.

    `pietanze` ha gia' passato i filtri uguali per tutti i pasti (stagione e
    tempo); "adatto al lavoro" dipende dal pasto e si applica qui.
    """

    pietanze: list[PiattoDB]
    # Le proteine che l'utente vuole almeno una volta a settimana.
    ammesse: set[str]
    usati: set[str]

    def scegli(self, pool: list[str], al_lavoro: bool) -> PiattoDB | None:
        """Un piatto per il pasto, o None se nessuna proteina ne ha uno adatto.

        In ordine di preferenza: le proteine ancora previste dalle frequenze
        (pool), e solo se nessuna ha un piatto adatto le altre ammesse, perche'
        un piatto in piu' di uova e' meglio di un pasto vuoto. In entrambi i
        casi prima i piatti nuovi, poi quelli gia' usati: ripetere un piatto e'
        meglio che superare la frequenza di un'altra proteina, che e' una scelta
        alimentare.

        Si estrae prima la proteina e poi il piatto: estraendo direttamente fra
        i piatti vincerebbero le proteine con piu' ricette in archivio.
        """
        adatti = [p for p in self.pietanze if p.adatto_al_lavoro or not al_lavoro]
        nuovi = [p for p in adatti if _chiave_nome(p.nome) not in self.usati]
        for proteine in (set(pool), self.ammesse):
            for candidati in (nuovi, adatti):
                # sorted: l'ordine di un set di stringhe cambia a ogni avvio di
                # Python, e a parita' di seme il menu non sarebbe riproducibile.
                possibili = sorted({p.proteina for p in candidati} & proteine)
                if not possibili:
                    continue
                proteina = random.choice(possibili)
                scelto = random.choice([p for p in candidati if p.proteina == proteina])
                self.usati.add(_chiave_nome(scelto.nome))
                return scelto
        return None


def _ripeti_come_avanzo(giorno_prima: str, pranzo: Slot, mappa_pasti: dict[Slot, Piatto],
                        pool_proteine: list[str]) -> list[tuple[Slot, Slot]]:
    """Nel 60% dei casi mette il piatto del pranzo anche nel giorno prima.

    Prima si prova il pranzo, poi la cena; se sono occupati, niente avanzo.
    Restituisce la coppia (dove si cucina, dove si mangia l'avanzo), o nulla.
    """
    piatto = mappa_pasti[pranzo]
    proteina = valore_enum(piatto.proteina)
    if random.random() >= 0.60 or proteina not in pool_proteine:
        return []
    libero = next((s for s in (f"{giorno_prima}_{m}" for m in MOMENTI) if s not in mappa_pasti),
                  None)
    if libero is None:
        return []
    mappa_pasti[libero] = piatto
    pool_proteine.remove(proteina)
    return [(libero, pranzo)]


def _scegli_pietanze(scelta: SceltaPietanze, pranzi_lavoro: set[Slot], giorni_nomi: list[str],
                     mappa_pasti: dict[Slot, Piatto], pool_proteine: list[str],
                     ) -> list[tuple[Slot, Slot]]:
    """Riempie mappa_pasti con le pietanze; restituisce le coppie di avanzi.

    Prima i pranzi lavorativi, dall'ultimo al primo: hanno il vincolo in piu'
    ("adatto al lavoro"), e il verso all'indietro serve agli avanzi, che si
    cucinano il giorno prima. Poi tutti gli altri pasti, in ordine.
    """
    legami: list[tuple[Slot, Slot]] = []

    def riempi(slot: Slot) -> bool:
        piatto = scelta.scegli(pool_proteine, slot in pranzi_lavoro)
        if piatto is None:
            return False
        mappa_pasti[slot] = Piatto.model_validate(piatto)
        # Una proteina "di riserva" puo' non essere nel pool: non c'e' nulla da scalare.
        if piatto.proteina in pool_proteine:
            pool_proteine.remove(piatto.proteina)
        return True

    for i in reversed(range(len(giorni_nomi))):
        pranzo = f"{giorni_nomi[i]}_pranzo"
        if pranzo not in pranzi_lavoro or pranzo in mappa_pasti:
            continue
        if riempi(pranzo) and i > 0:
            legami += _ripeti_come_avanzo(giorni_nomi[i - 1], pranzo, mappa_pasti, pool_proteine)

    for slot in slot_in_ordine(giorni_nomi):
        if slot not in mappa_pasti and not riempi(slot):
            # Pool vuoto: nessuna proteina ha una frequenza maggiore di zero.
            mancante = random.choice(sorted(set(pool_proteine)) or ["un piatto"])
            mappa_pasti[slot] = _segnaposto(f"Manca {mancante}")
    return legami


def _con_scelta_d_archivio(mappa_pasti: dict[Slot, Piatto],
                           archivio: list[PiattoDB]) -> dict[Slot, Piatto]:
    """Sui piatti bloccati d'archivio la spunta del contorno e' quella del database.

    Il piatto bloccato arriva dal client, che puo' non mandare il campo o averne
    uno vecchio (spunta cambiata in un'altra scheda). Pasti a mano e piatti non
    piu' in archivio restano come sono: non c'e' un valore da cui prenderlo.
    """
    scelte = {p.id: p.vuole_contorno for p in archivio if p.id != ID_SEGNAPOSTO}
    return {slot: piatto.model_copy(update={"vuole_contorno": scelte[piatto.id]})
            if piatto.id in scelte else piatto
            for slot, piatto in mappa_pasti.items()}


def _nel_menu(piatto: Piatto, ruolo: Ruolo,
              ingredienti: list[RigaIngrediente] | None = None) -> PiattoNelMenu:
    """Colloca un piatto nel menu con il suo ruolo.

    Il piatto puo' essere gia' un PiattoNelMenu (un pasto bloccato), con il
    suo ruolo e la sua ricetta: i campi espliciti vincono, e la ricetta di un
    pasto scritto a mano non si perde.
    """
    campi = piatto.model_dump()
    campi["ruolo"] = ruolo
    if ingredienti is not None:
        campi["ingredienti"] = ingredienti
    return PiattoNelMenu(**campi)


def genera_menu_ordinato(db: Session, richiesta: Richiesta) -> Risposta:
    macro = db.query(MacroDB).all()
    frequenza_ideale = {m.proteina: m.frequenza for m in macro}
    tutti_piatti = db.query(PiattoDB).all()

    # Pietanze e contorni si bloccano separatamente: le frequenze delle
    # proteine e i posti liberi riguardano solo le pietanze.
    pasti_bloccati = richiesta.pasti_bloccati or []
    pietanze_bloccate = [pb for pb in pasti_bloccati if pb.ruolo == Ruolo.PIETANZA]
    contorni_bloccati = {f"{pb.giorno}_{pb.momento}": pb.piatto
                         for pb in pasti_bloccati if pb.ruolo == Ruolo.CONTORNO}
    mappa_pasti = _con_scelta_d_archivio(
        {f"{pb.giorno}_{pb.momento}": pb.piatto for pb in pietanze_bloccate}, tutti_piatti)

    frequenza_residua = frequenza_ideale.copy()
    # mappa_pasti e non pietanze_bloccate: due blocchi sullo stesso pasto ne
    # occupano uno solo.
    for bloccata in mappa_pasti.values():
        prot = valore_enum(bloccata.proteina)
        if prot in frequenza_residua:
            frequenza_residua[prot] = max(0, frequenza_residua[prot] - 1)

    ammesse = {proteina for proteina, volte in frequenza_ideale.items() if volte}
    posti_liberi = len(GIORNI) * len(MOMENTI) - len(mappa_pasti)
    pool_proteine = genera_pool_proteine_dinamico(frequenza_residua, ammesse, posti_liberi)

    # date.today() e non datetime.now(UTC): la settimana del menu segue il
    # calendario locale di chi lo usa, non un istante assoluto.
    data_inizio = richiesta.data_inizio_settimana or date.today()  # noqa: DTZ011
    # Ordine REALE della settimana: con inizio di mercoledi' il "giorno prima"
    # di mercoledi' non esiste (e' l'inizio), mentre quello di lunedi' e'
    # domenica. Conta per gli avanzi, che si cucinano il giorno precedente.
    giorni_nomi = giorni_dal(data_inizio)
    pranzi_lavoro = {f"{g.value.replace('ì', 'i')}_pranzo" for g in richiesta.giorni_lavorativi}
    stagioni = [s.value for s in richiesta.stagioni or []]
    scelta = SceltaPietanze(
        pietanze=[p for p in tutti_piatti if p.tipologia != Tipologia.CONTORNO.value
                  and stagione_compatibile(p.stagione, stagioni)
                  and p.tempo <= richiesta.tempo_massimo],
        ammesse=ammesse,
        usati={_chiave_nome(p.nome) for p in mappa_pasti.values()},
    )
    legami = _scegli_pietanze(scelta, pranzi_lavoro, giorni_nomi, mappa_pasti, pool_proteine)

    # CONTORNI: dopo le pietanze, perche' dipendono dalla loro tipologia.
    ordine = slot_in_ordine(giorni_nomi)
    senza_contorno = {f"{s.giorno}_{s.momento}" for s in richiesta.senza_contorno or []}
    bisogno = {slot for slot, piatto in mappa_pasti.items()
               if vuole_contorno(piatto) and slot not in contorni_bloccati.keys() | senza_contorno}
    contorni_db = [p for p in tutti_piatti if p.tipologia == Tipologia.CONTORNO.value]
    mappa_contorni = scegli_contorni(abbina_contorni(ordine, bisogno, legami), contorni_db,
                                     richiesta.tempo_massimo, pranzi_lavoro,
                                     contorni_bloccati.values())
    mappa_contorni.update(contorni_bloccati)

    # 6. COSTRUZIONE RISPOSTA: in ogni pasto prima la pietanza, poi il contorno.
    pasti_sett: dict[str, Pasti] = {}
    for g in giorni_nomi:
        pasti: dict[str, list[PiattoNelMenu]] = {}
        for m in MOMENTI:
            slot = f"{g}_{m}"
            pasti[m] = []
            if slot in mappa_pasti:
                pasti[m].append(_nel_menu(mappa_pasti[slot], Ruolo.PIETANZA))
            if slot in mappa_contorni:
                pasti[m].append(_nel_menu(mappa_contorni[slot], Ruolo.CONTORNO))
        pasti_sett[g] = Pasti(**pasti)

    return Risposta(
        giorno_inizio_settimana=_giorno_inizio(data_inizio),
        data_inizio_settimana=data_inizio,
        tabella=Pasti_settimana(**pasti_sett)
    )

def _scrivi_pasti(db_session: Session, settimana: SettimanaDB, risposta: Risposta) -> None:
    """Una riga di pasti_salvati per piatto, con le persone e le ricette fuori archivio."""
    presenze = {(p.giorno, p.momento): p.persone for p in risposta.presenze
                if p.persone != risposta.persone}
    for g in GIORNI:
        pasti_giorno = getattr(risposta.tabella, g)
        for m in MOMENTI:
            for p in getattr(pasti_giorno, m):
                fuori_archivio = p.id == ID_SEGNAPOSTO
                pasto = PastoSalvatoDB(
                    settimana_id=settimana.id,
                    giorno=g,
                    momento=m,
                    piatto_id=None if fuori_archivio else p.id,
                    nome_manuale=p.nome if fuori_archivio else None,
                    proteina_manuale=valore_enum(p.proteina) if fuori_archivio else None,
                    ruolo=valore_enum(p.ruolo),
                    persone=presenze.get((g, m)),
                )
                db_session.add(pasto)
                if fuori_archivio and p.ingredienti:
                    db_session.flush()  # serve l'id del pasto a cui appoggiare la ricetta
                    salva_ricetta_pasto(db_session, pasto.id, p.ingredienti)


class PiattiEliminati(Exception):
    """Il menu da salvare contiene piatti che in archivio non ci sono piu'."""

    def __init__(self, nomi: list[str]) -> None:
        super().__init__(f"Non piu' in archivio: {', '.join(nomi)}. "
                         "Scegli un altro piatto per quei pasti e salva di nuovo.")


def _verifica_piatti_esistenti(db: Session, risposta: Risposta) -> None:
    """Un piatto puo' sparire mentre il menu e' a video (altra scheda, telefono).

    Senza questo controllo la foreign key fermerebbe comunque il salvataggio,
    ma con un errore generico che non dice quale piatto cambiare.
    """
    usati = {p.id: p.nome for g in GIORNI for m in MOMENTI
             for p in getattr(getattr(risposta.tabella, g), m) if p.id != ID_SEGNAPOSTO}
    esistenti = {pid for (pid,) in db.query(PiattoDB.id).filter(PiattoDB.id.in_(usati))}
    mancanti = sorted({nome for pid, nome in usati.items() if pid not in esistenti})
    if mancanti:
        raise PiattiEliminati(mancanti)


def salva_menu_settimanale(db_session: Session, risposta: Risposta) -> bool:
    """Salva (o sovrascrive) la settimana e RIGENERA la sua lista della spesa.

    Tutto in un solo commit: menu e lista non possono divergere, e una lista
    che non corrisponde al menu salvato non puo' esistere.

    Solleva RicettaNonValida (un ingrediente scritto a mano con un'unita'
    diversa da quella del catalogo): e' un errore dell'utente, da mostrargli
    con un 409, non un "errore nel salvataggio" generico. Lo stesso vale per
    PiattiEliminati, controllato prima di scrivere qualunque cosa.
    """
    _verifica_piatti_esistenti(db_session, risposta)
    try:
        settimana = db_session.query(SettimanaDB).filter(
            SettimanaDB.data_inizio == risposta.data_inizio_settimana
        ).first()

        if settimana:
            # Le ricette dei pasti a mano se ne vanno con i pasti (ON DELETE CASCADE).
            db_session.query(PastoSalvatoDB).filter(
                PastoSalvatoDB.settimana_id == settimana.id
            ).delete()
        else:
            settimana = SettimanaDB(data_inizio=risposta.data_inizio_settimana)
            db_session.add(settimana)
            db_session.flush()

        settimana.persone = risposta.persone
        _scrivi_pasti(db_session, settimana, risposta)
        salva_lista(db_session, settimana, componi_lista(occorrenze(db_session, risposta)))
        db_session.commit()
        return True
    except RicettaNonValida:
        db_session.rollback()
        raise
    except Exception as e:  # noqa: BLE001 - confine della richiesta: si risponde False, non si propaga
        db_session.rollback()
        print(f"Errore salvataggio: {e}")
        return False


# --- Storico dei menu salvati -----------------------------------------------

def elenca_settimane(db: Session) -> list[SettimanaRiepilogo]:
    """Settimane salvate, dalla piu' recente, con il numero di pasti di ognuna.

    Un'unica query con LEFT JOIN + COUNT invece di caricare ogni settimana con
    i suoi pasti: per un elenco serve solo il conteggio. LEFT (outerjoin) e non
    INNER perche' una settimana senza pasti deve comparire con 0, non sparire.

    Le righe con data_inizio NULL (possibili: la colonna non e' NOT NULL) sono
    escluse: non si potrebbero aprire, perche' la data e' l'indirizzo della
    settimana negli endpoint successivi.

    Si contano gli SLOT distinti (giorno + momento), non le righe: con i
    contorni un pasto occupa due righe, e "26 pasti" per una settimana da 14
    sarebbe fuorviante. concat() diventa "||" su SQLite e CONCAT() su MySQL:
    lo traduce SQLAlchemy. Con il LEFT JOIN senza pasti vale NULL, che
    COUNT(DISTINCT) ignora: il risultato e' 0.
    """
    slot = PastoSalvatoDB.giorno.concat(PastoSalvatoDB.momento)
    righe = (
        db.query(SettimanaDB.data_inizio, func.count(func.distinct(slot)))
        .outerjoin(PastoSalvatoDB, PastoSalvatoDB.settimana_id == SettimanaDB.id)
        .filter(SettimanaDB.data_inizio.is_not(None))
        .group_by(SettimanaDB.id, SettimanaDB.data_inizio)
        .order_by(SettimanaDB.data_inizio.desc())
        .all()
    )
    return [SettimanaRiepilogo(data_inizio=data, pasti=conteggio) for data, conteggio in righe]


def _piatto_da_pasto(pasto: PastoSalvatoDB,
                     ricetta: list[RigaIngrediente] | None) -> PiattoNelMenu:
    """Ricostruisce il Piatto di un pasto salvato: l'inverso di salva_menu_settimanale.

    Con piatto_id il piatto viene dall'archivio; senza, e' un pasto fuori
    archivio (scritto a mano, segnaposto, o staccato da un piatto modificato o
    eliminato), salvato per nome e proteina, e torna a essere un id sentinella
    con la sua eventuale ricetta.
    Il ruolo NULL (menu salvati prima dei contorni) vale "pietanza".
    """
    ruolo = Ruolo(pasto.ruolo) if pasto.ruolo else Ruolo.PIETANZA
    if pasto.piatto is not None:
        return _nel_menu(Piatto.model_validate(pasto.piatto), ruolo)
    return _nel_menu(_segnaposto(pasto.nome_manuale or "Pasto senza nome",
                                 pasto.proteina_manuale), ruolo, ricetta)


def leggi_settimana(db: Session, data_inizio: date) -> Risposta | None:
    """Rilegge una settimana salvata nella stessa forma prodotta dal generatore.

    Stessa forma = stesso codice di disegno nel frontend, e la settimana si puo'
    rimandare cosi' com'e' a POST /menu/salva.
    """
    settimana = db.query(SettimanaDB).filter(SettimanaDB.data_inizio == data_inizio).first()
    if settimana is None:
        return None

    # Ordine per id = ordine di inserimento: rende stabile la lettura quando
    # uno slot contiene piu' di un piatto.
    pasti = (
        db.query(PastoSalvatoDB)
        .filter(PastoSalvatoDB.settimana_id == settimana.id)
        .order_by(PastoSalvatoDB.id)
        .all()
    )
    ricette = ricette_dei_pasti(db, {p.id for p in pasti if p.piatto_id is None})
    tabella: dict[str, Pasti] = {g: Pasti() for g in GIORNI}
    presenze: dict[tuple[str, str], int] = {}
    for pasto in pasti:
        # Una riga con giorno o momento sconosciuto non deve far fallire la
        # lettura dell'intera settimana: viene saltata.
        if pasto.giorno not in tabella or pasto.momento not in MOMENTI:
            continue
        piatto = _piatto_da_pasto(pasto, ricette.get(pasto.id))
        getattr(tabella[pasto.giorno], pasto.momento).append(piatto)
        if pasto.persone is not None:
            presenze[(pasto.giorno, pasto.momento)] = pasto.persone

    return Risposta(
        giorno_inizio_settimana=_giorno_inizio(data_inizio),
        data_inizio_settimana=data_inizio,
        tabella=Pasti_settimana(**tabella),
        persone=settimana.persone or PERSONE_DEFAULT,
        presenze=[PresenzaSlot(giorno=g, momento=m, persone=n)
                  for (g, m), n in presenze.items()],
    )


def crea_lista_da_salvata(db: Session, data_inizio: date) -> ListaSpesa | None:
    """Crea la lista di una settimana gia' salvata. None se la settimana non c'e'.

    Serve alle settimane salvate prima della 1.2.0, che non hanno una lista:
    per tutte le altre la lista nasce con il salvataggio del menu.
    """
    risposta = leggi_settimana(db, data_inizio)
    settimana = db.query(SettimanaDB).filter(SettimanaDB.data_inizio == data_inizio).first()
    if risposta is None or settimana is None:
        return None
    salva_lista(db, settimana, componi_lista(occorrenze(db, risposta)))
    db.commit()
    return leggi_lista(db, data_inizio)


def elimina_settimana(db: Session, data_inizio: date) -> bool:
    """Cancella una settimana e i suoi pasti. False se la settimana non esiste.

    I pasti vanno cancellati prima della settimana: pasti_salvati.settimana_id
    e' una foreign key senza ON DELETE CASCADE. Le due DELETE stanno nella
    stessa transazione, quindi non puo' restare una settimana a meta'. Le
    ricette dei pasti e la lista della spesa le toglie il database (CASCADE).
    """
    settimana = db.query(SettimanaDB).filter(SettimanaDB.data_inizio == data_inizio).first()
    if settimana is None:
        return False
    db.query(PastoSalvatoDB).filter(PastoSalvatoDB.settimana_id == settimana.id).delete()
    db.delete(settimana)
    db.commit()
    return True


# --- Inserimento di piu' piatti insieme ---------------------------------------

class PiattiDuplicati(Exception):
    """Alcune righe del batch ripetono un piatto gia' presente o un'altra riga."""

    def __init__(self, indici: list[int]) -> None:
        super().__init__(f"Righe duplicate: {indici}")
        self.indici = indici


def _chiave_piatto(nome: str, proteina: object) -> tuple[str, object]:
    """Chiave di unicita' (nome, proteina), la stessa di popola_db e della migrazione 0002.

    Il nome e' confrontato senza maiuscole e spazi ai bordi: "Pasta al pesto"
    e "pasta al pesto " sono lo stesso piatto per chi usa l'interfaccia, e la
    collation di MySQL li considererebbe uguali in ogni caso.
    """
    return (nome.strip().casefold(), valore_enum(proteina))


def _indici_duplicati(db: Session, piatti: list[PiattoCreate]) -> list[int]:
    esistenti = {_chiave_piatto(nome or "", proteina)
                 for nome, proteina in db.query(PiattoDB.nome, PiattoDB.proteina).all()}
    prima_riga: dict[tuple[str, object], int] = {}
    duplicati: set[int] = set()
    for indice, piatto in enumerate(piatti):
        chiave = _chiave_piatto(piatto.nome, piatto.proteina)
        if chiave in esistenti:
            duplicati.add(indice)
        if chiave in prima_riga:
            # Si segnalano entrambe le righe: chi corregge deve vederle tutte e due.
            duplicati.update({indice, prima_riga[chiave]})
        prima_riga.setdefault(chiave, indice)
    return sorted(duplicati)


def aggiungi_piatti(db: Session, piatti: list[PiattoCreate]) -> list[int]:
    """Inserisce tutti i piatti in una sola transazione: o entrano tutti o nessuno.

    Restituisce gli id assegnati, nell'ordine delle righe: servono a chi
    aggiunge all'archivio un pasto scritto nel generatore, che da quel momento
    punta al piatto vero.

    Tutto-o-niente perche' dall'interfaccia e' molto piu' semplice correggere
    le righe sbagliate e ripremere "Salva" che capire quali righe sono gia'
    entrate e quali no.

    Il controllo dei duplicati avviene prima di scrivere: nessun vincolo
    UNIQUE sulla tabella lo farebbe al posto nostro, e aggiungerlo vorrebbe
    dire una migrazione. Solleva PiattiDuplicati con gli indici delle righe.
    """
    duplicati = _indici_duplicati(db, piatti)
    if duplicati:
        raise PiattiDuplicati(duplicati)

    nuovi = [PiattoDB(**_valori_db(piatto), vuole_contorno=piatto.vuole_contorno)
             for piatto in piatti]
    db.add_all(nuovi)
    db.flush()  # assegna gli id, che servono alle ricette
    for indice, (riga, nuovo) in enumerate(zip(piatti, nuovi, strict=True)):
        if riga.ingredienti is None:
            continue
        try:
            salva_ricetta_piatto(db, nuovo.id, riga.ingredienti)
        except RicettaNonValida as e:
            e.piatto = indice  # quale piatto del batch: il frontend evidenzia quella riga
            raise
    db.commit()
    return [nuovo.id for nuovo in nuovi]


# --- Modifica ed eliminazione con distacco dai menu salvati ---------------------

class PiattoDuplicato(Exception):
    """Un altro piatto in archivio ha gia' la stessa coppia (nome, proteina)."""


def _stacca_dai_menu_salvati(db: Session, piatto: PiattoDB) -> int:
    """Trasforma i pasti salvati che usano il piatto in copie fuori archivio.

    Un menu salvato e' un documento storico: deve continuare a mostrare il
    piatto com'era quando e' stato scelto, anche se in archivio cambia nome o
    sparisce. Per questo, PRIMA di modificarlo o eliminarlo, ogni pasto che lo
    usa perde il collegamento (piatto_id = NULL) e conserva nome e proteina di
    adesso in nome_manuale e proteina_manuale.

    E' anche cio' che rende possibile eliminare un piatto usato nello storico:
    pasti_salvati.piatto_id e' una foreign key senza ON DELETE, e prima
    l'eliminazione falliva con 409.

    Anche la ricetta viene copiata nei pasti staccati (pasto_ingredienti):
    senza, una lista ricreata di quella settimana li tratterebbe come piatti
    senza ingredienti.

    Un solo UPDATE per tutti i pasti; restituisce quanti ne ha staccati.
    synchronize_session=False: nessun oggetto PastoSalvatoDB e' caricato in
    questa sessione, quindi non c'e' nulla da riallineare in memoria.
    """
    pasti_ids = [pid for (pid,) in
                 db.query(PastoSalvatoDB.id).filter(PastoSalvatoDB.piatto_id == piatto.id)]
    copia_ricetta_nei_pasti(db, piatto.id, pasti_ids)
    return db.query(PastoSalvatoDB).filter(PastoSalvatoDB.piatto_id == piatto.id).update(
        {
            PastoSalvatoDB.piatto_id: None,
            PastoSalvatoDB.nome_manuale: piatto.nome,
            PastoSalvatoDB.proteina_manuale: piatto.proteina,
        },
        synchronize_session=False,
    )


def _valori_db(dati: PiattoCreate) -> dict[str, object]:
    """I campi la cui modifica stacca lo storico.

    vuole_contorno resta fuori apposta: non cambia il piatto, solo come il
    generatore lo accompagna.
    """
    return {
        "nome": dati.nome,
        "proteina": valore_enum(dati.proteina),
        "stagione": valore_enum(dati.stagione),
        "tempo": dati.tempo,
        "adatto_al_lavoro": dati.adatto_al_lavoro,
        "tipologia": valore_enum(dati.tipologia),
    }


def _aggiorna_campi(db: Session, piatto: PiattoDB, dati: PiattoCreate) -> int:
    """Applica nome, proteina, ecc. staccando prima lo storico. Restituisce gli staccati.

    Se nessun campo cambia non si stacca nulla: risalvare senza modifiche non
    deve scollegare lo storico.
    """
    nuovi = _valori_db(dati)
    if all(getattr(piatto, campo) == valore for campo, valore in nuovi.items()):
        return 0

    chiave = _chiave_piatto(dati.nome, dati.proteina)
    altri = db.query(PiattoDB.nome, PiattoDB.proteina).filter(PiattoDB.id != piatto.id).all()
    if any(_chiave_piatto(nome or "", proteina) == chiave for nome, proteina in altri):
        raise PiattoDuplicato(f"Esiste gia' un piatto \"{dati.nome}\" con la stessa proteina.")

    staccati = _stacca_dai_menu_salvati(db, piatto)
    for campo, valore in nuovi.items():
        setattr(piatto, campo, valore)
    return staccati


def modifica_piatto(db: Session, piatto_id: int, dati: PiattoCreate) -> int | None:
    """Aggiorna un piatto e la sua ricetta. None se non esiste; altrimenti i pasti staccati.

    Solleva PiattoDuplicato se il nuovo (nome, proteina) appartiene a un altro
    piatto, RicettaNonValida se la ricetta non si accorda con il catalogo.

    Cambiare solo la ricetta NON stacca lo storico: di solito e' una
    correzione, e le liste gia' salvate non cambiano comunque (sono
    fotografie). L'ordine conta: prima il distacco, che copia la ricetta
    VECCHIA nei pasti staccati, poi la ricetta nuova.
    """
    piatto = db.get(PiattoDB, piatto_id)
    if piatto is None:
        return None
    staccati = _aggiorna_campi(db, piatto, dati)
    if dati.vuole_contorno is not None:
        piatto.vuole_contorno = dati.vuole_contorno
    if dati.ingredienti is not None:
        salva_ricetta_piatto(db, piatto.id, dati.ingredienti)
    db.commit()
    return staccati


def elimina_piatto(db: Session, piatto_id: int) -> int | None:
    """Elimina un piatto. None se non esiste; altrimenti i pasti salvati staccati."""
    piatto = db.get(PiattoDB, piatto_id)
    if piatto is None:
        return None
    staccati = _stacca_dai_menu_salvati(db, piatto)
    db.delete(piatto)
    db.commit()
    return staccati
