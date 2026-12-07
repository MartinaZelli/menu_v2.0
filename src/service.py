import random
from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.database import MacroDB, PastoSalvatoDB, PiattoDB, SettimanaDB
from src.enums import Giorni_settimana, Stagione, valore_enum
from src.piatto import Piatto, PiattoCreate
from src.richiesta_menu import Richiesta
from src.risposta_menu import Pasti, Pasti_settimana, Risposta, SettimanaRiepilogo

# Chiavi dei giorni SENZA accento: sono i nomi dei campi di Pasti_settimana e i
# valori della colonna pasti_salvati.giorno. Prima la stessa lista era ripetuta
# in ogni funzione che la usava.
GIORNI: list[str] = ["lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"]
MOMENTI: list[str] = ["pranzo", "cena"]

# Valore sentinella dei pasti che non corrispondono a un piatto in archivio:
# i segnaposto "Manca ..." del generatore e i pasti scritti a mano.
ID_SEGNAPOSTO: int = 999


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


def genera_pool_proteine_dinamico(frequenza: dict[str, int], totale_target: int) -> list[str]:
    pool = []
    for prot, qta in frequenza.items():
        pool.extend([prot] * qta)
    
    proteine_chiave = list(frequenza.keys())
    if not proteine_chiave:
        proteine_chiave = ["legumi", "carne bianca", "carne rossa", "pesce", "uova", "latticini"]

    while len(pool) < totale_target:
        pool.append(random.choice(proteine_chiave))
    
    random.shuffle(pool)
    return pool[:totale_target]

def genera_menu_ordinato(db: Session, richiesta: Richiesta) -> Risposta:
    macro = db.query(MacroDB).all()
    frequenza_ideale = {m.proteina: m.frequenza for m in macro}
    tutti_piatti = db.query(PiattoDB).all()

    pasti_bloccati = richiesta.pasti_bloccati or []
    mappa_pasti = {f"{pb.giorno}_{pb.momento}": pb.piatto for pb in pasti_bloccati}
    
    frequenza_residua = frequenza_ideale.copy()
    for pb in pasti_bloccati:
        prot = valore_enum(pb.piatto.proteina)
        if prot in frequenza_residua:
            frequenza_residua[prot] = max(0, frequenza_residua[prot] - 1)

    posti_liberi = 14 - len(pasti_bloccati)
    pool_proteine = genera_pool_proteine_dinamico(frequenza_residua, posti_liberi)

    # date.today() e non datetime.now(UTC): la settimana del menu segue il
    # calendario locale di chi lo usa, non un istante assoluto.
    data_inizio = richiesta.data_inizio_settimana or date.today()  # noqa: DTZ011
    # Ordine REALE della settimana: con inizio di mercoledi' il "giorno prima"
    # di mercoledi' non esiste (e' l'inizio), mentre quello di lunedi' e'
    # domenica. Conta per gli avanzi, che si cucinano il giorno precedente.
    giorni_nomi = giorni_dal(data_inizio)
    # Normalizzazione giorni lavorativi senza accenti
    giorni_lavorativi_nomi = [g.value.replace("ì", "i") for g in richiesta.giorni_lavorativi]
    stagioni_richieste = [s.value for s in richiesta.stagioni] if richiesta.stagioni else []

    # 4. LOGICA "LAZY" - PRANZI LAVORATIVI A RITROSO
    # Posizioni nella settimana dei giorni lavorativi, dall'ultima alla prima.
    # Prima erano gli indici fissi 4..0 (venerdi'..lunedi'), validi solo per
    # una settimana che parte di lunedi'.
    posizioni_lavorative = [i for i, g in enumerate(giorni_nomi) if g in giorni_lavorativi_nomi]
    for i in reversed(posizioni_lavorative):
        giorno_corr = giorni_nomi[i]
        chiave_pranzo = f"{giorno_corr}_pranzo"

        if chiave_pranzo not in mappa_pasti and pool_proteine:
            prot_scelta = random.choice(list(set(pool_proteine)))
            
            candidati = [p for p in tutti_piatti if 
                        p.proteina == prot_scelta and
                        stagione_compatibile(p.stagione, stagioni_richieste) and
                        p.tempo <= richiesta.tempo_massimo and
                        p.adatto_al_lavoro]

            if candidati:
                piatto_db = random.choice(candidati)
                # Conversione sicura da DB a Pydantic
                piatto_pydantic = Piatto.model_validate(piatto_db)
                mappa_pasti[chiave_pranzo] = piatto_pydantic
                pool_proteine.remove(prot_scelta)

                # RIPETIZIONE (60%)
                if random.random() < 0.60 and prot_scelta in pool_proteine:
                    ripetuto = False
                    if i > 0:
                        chiave_prec_p = f"{giorni_nomi[i-1]}_pranzo"
                        if chiave_prec_p not in mappa_pasti:
                            mappa_pasti[chiave_prec_p] = piatto_pydantic
                            pool_proteine.remove(prot_scelta)
                            ripetuto = True
                    
                    if not ripetuto and i > 0:
                        chiave_prec_c = f"{giorni_nomi[i-1]}_cena"
                        if chiave_prec_c not in mappa_pasti:
                            mappa_pasti[chiave_prec_c] = piatto_pydantic
                            pool_proteine.remove(prot_scelta)

    # 5. RIEMPIMENTO RIMANENTI
    for giorno in giorni_nomi:
        for momento in ["pranzo", "cena"]:
            chiave = f"{giorno}_{momento}"
            if chiave not in mappa_pasti and pool_proteine:
                prot_scelta = random.choice(list(set(pool_proteine)))
                is_lavoro = (giorno in giorni_lavorativi_nomi and momento == "pranzo")
                
                candidati = [p for p in tutti_piatti if 
                            p.proteina == prot_scelta and
                            stagione_compatibile(p.stagione, stagioni_richieste) and
                            p.tempo <= richiesta.tempo_massimo and
                            (not is_lavoro or p.adatto_al_lavoro)]
                
                if candidati:
                    p_db = random.choice(candidati)
                    mappa_pasti[chiave] = Piatto.model_validate(p_db)
                    pool_proteine.remove(prot_scelta)
                else:
                    mappa_pasti[chiave] = _segnaposto(f"Manca {prot_scelta}")

    # 6. COSTRUZIONE RISPOSTA
    pasti_sett = {}
    for g in giorni_nomi:
        pasti_sett[g] = Pasti(
            pranzo=[mappa_pasti.get(f"{g}_pranzo")] if mappa_pasti.get(f"{g}_pranzo") else [],
            cena=[mappa_pasti.get(f"{g}_cena")] if mappa_pasti.get(f"{g}_cena") else []
        )

    return Risposta(
        giorno_inizio_settimana=_giorno_inizio(data_inizio),
        data_inizio_settimana=data_inizio,
        tabella=Pasti_settimana(**pasti_sett)
    )

def salva_menu_settimanale(db_session: Session, risposta: Risposta) -> bool:
    try:
        settimana = db_session.query(SettimanaDB).filter(
            SettimanaDB.data_inizio == risposta.data_inizio_settimana
        ).first()

        if settimana:
            db_session.query(PastoSalvatoDB).filter(
                PastoSalvatoDB.settimana_id == settimana.id
            ).delete()
        else:
            settimana = SettimanaDB(data_inizio=risposta.data_inizio_settimana)
            db_session.add(settimana)
            db_session.flush()

        for g in GIORNI:
            pasti_giorno = getattr(risposta.tabella, g)
            for m in MOMENTI:
                lista = getattr(pasti_giorno, m)
                for p in lista:
                    if p:
                        db_session.add(PastoSalvatoDB(
                            settimana_id=settimana.id,
                            giorno=g,
                            momento=m,
                            piatto_id=p.id if p.id != ID_SEGNAPOSTO else None,
                            nome_manuale=p.nome if p.id == ID_SEGNAPOSTO else None,
                            proteina_manuale=(valore_enum(p.proteina)
                                              if p.id == ID_SEGNAPOSTO else None),
                        ))
        db_session.commit()
        return True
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
    """
    righe = (
        db.query(SettimanaDB.data_inizio, func.count(PastoSalvatoDB.id))
        .outerjoin(PastoSalvatoDB, PastoSalvatoDB.settimana_id == SettimanaDB.id)
        .filter(SettimanaDB.data_inizio.is_not(None))
        .group_by(SettimanaDB.id, SettimanaDB.data_inizio)
        .order_by(SettimanaDB.data_inizio.desc())
        .all()
    )
    return [SettimanaRiepilogo(data_inizio=data, pasti=conteggio) for data, conteggio in righe]


def _piatto_da_pasto(pasto: PastoSalvatoDB) -> Piatto:
    """Ricostruisce il Piatto di un pasto salvato: l'inverso di salva_menu_settimanale.

    Con piatto_id il piatto viene dall'archivio; senza, e' un pasto fuori
    archivio (scritto a mano, segnaposto, o staccato da un piatto modificato o
    eliminato), salvato per nome e proteina, e torna a essere un id sentinella.
    """
    if pasto.piatto is not None:
        return Piatto.model_validate(pasto.piatto)
    return _segnaposto(pasto.nome_manuale or "Pasto senza nome", pasto.proteina_manuale)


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
    tabella: dict[str, Pasti] = {g: Pasti() for g in GIORNI}
    for pasto in pasti:
        # Una riga con giorno o momento sconosciuto non deve far fallire la
        # lettura dell'intera settimana: viene saltata.
        if pasto.giorno not in tabella or pasto.momento not in MOMENTI:
            continue
        getattr(tabella[pasto.giorno], pasto.momento).append(_piatto_da_pasto(pasto))

    return Risposta(giorno_inizio_settimana=_giorno_inizio(data_inizio),
                    data_inizio_settimana=data_inizio, tabella=Pasti_settimana(**tabella))


def elimina_settimana(db: Session, data_inizio: date) -> bool:
    """Cancella una settimana e i suoi pasti. False se la settimana non esiste.

    I pasti vanno cancellati prima della settimana: pasti_salvati.settimana_id
    e' una foreign key senza ON DELETE CASCADE. Le due DELETE stanno nella
    stessa transazione, quindi non puo' restare una settimana a meta'.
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


def aggiungi_piatti(db: Session, piatti: list[PiattoCreate]) -> int:
    """Inserisce tutti i piatti in una sola transazione: o entrano tutti o nessuno.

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

    db.add_all([PiattoDB(**_valori_db(piatto)) for piatto in piatti])
    db.commit()
    return len(piatti)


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

    Un solo UPDATE per tutti i pasti; restituisce quanti ne ha staccati.
    synchronize_session=False: nessun oggetto PastoSalvatoDB e' caricato in
    questa sessione, quindi non c'e' nulla da riallineare in memoria.
    """
    return db.query(PastoSalvatoDB).filter(PastoSalvatoDB.piatto_id == piatto.id).update(
        {
            PastoSalvatoDB.piatto_id: None,
            PastoSalvatoDB.nome_manuale: piatto.nome,
            PastoSalvatoDB.proteina_manuale: piatto.proteina,
        },
        synchronize_session=False,
    )


def _valori_db(dati: PiattoCreate) -> dict[str, object]:
    return {
        "nome": dati.nome,
        "proteina": valore_enum(dati.proteina),
        "stagione": valore_enum(dati.stagione),
        "tempo": dati.tempo,
        "adatto_al_lavoro": dati.adatto_al_lavoro,
        "tipologia": valore_enum(dati.tipologia),
    }


def modifica_piatto(db: Session, piatto_id: int, dati: PiattoCreate) -> int | None:
    """Aggiorna un piatto. None se non esiste; altrimenti i pasti salvati staccati.

    Se nessun campo cambia non si stacca nulla: risalvare senza modifiche non
    deve scollegare lo storico. Solleva PiattoDuplicato se il nuovo
    (nome, proteina) appartiene a un altro piatto.
    """
    piatto = db.get(PiattoDB, piatto_id)
    if piatto is None:
        return None

    nuovi = _valori_db(dati)
    if all(getattr(piatto, campo) == valore for campo, valore in nuovi.items()):
        return 0

    chiave = _chiave_piatto(dati.nome, dati.proteina)
    altri = db.query(PiattoDB.nome, PiattoDB.proteina).filter(PiattoDB.id != piatto_id).all()
    if any(_chiave_piatto(nome or "", proteina) == chiave for nome, proteina in altri):
        raise PiattoDuplicato(f"Esiste gia' un piatto \"{dati.nome}\" con la stessa proteina.")

    staccati = _stacca_dai_menu_salvati(db, piatto)
    for campo, valore in nuovi.items():
        setattr(piatto, campo, valore)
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
