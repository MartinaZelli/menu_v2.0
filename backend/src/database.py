from collections.abc import Iterator

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import Session, declarative_base, relationship, sessionmaker

from src.config import DATABASE_URL

Base = declarative_base()

# --- TABELLA MACRO ---
class MacroDB(Base):
    __tablename__ = "macro"
    id = Column(Integer, primary_key=True, index=True)
    # MySQL richiede una lunghezza per le colonne UNIQUE
    proteina = Column(String(50), unique=True)
    frequenza = Column(Integer)

# --- TABELLA PIATTO ---
class PiattoDB(Base):
    __tablename__ = "piatti"
    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(255))
    proteina = Column(String(50))
    stagione = Column(String(50))
    tempo = Column(Integer)
    adatto_al_lavoro = Column(Boolean)
    tipologia = Column(String(50))
    # Aggiunta dalla migrazione 0007. NULL = nessuno ha scelto: vale "si'". Conta
    # solo per primi e secondi, gli unici che ricevono un contorno.
    vuole_contorno = Column(Boolean, nullable=True)

# --- TABELLA TOTALE (Settimana) ---
class SettimanaDB(Base):
    __tablename__ = "settimane"
    id = Column(Integer, primary_key=True, index=True)
    data_inizio = Column(Date, unique=True)
    # Aggiunta dalla migrazione 0005. NULL = settimana salvata prima della
    # 1.2.0: vale PERSONE_DEFAULT (src/costanti.py).
    persone = Column(Integer, nullable=True)
    pasti = relationship("PastoSalvatoDB", back_populates="settimana")

# --- TABELLA PASTI SALVATI ---
class PastoSalvatoDB(Base):
    __tablename__ = "pasti_salvati"
    id = Column(Integer, primary_key=True, index=True)
    settimana_id = Column(Integer, ForeignKey("settimane.id"))
    giorno = Column(String(20))
    momento = Column(String(20))
    piatto_id = Column(Integer, ForeignKey("piatti.id"))
    nome_manuale = Column(String(255), nullable=True)
    # Aggiunta dalla migrazione 0003. Come nome_manuale, vale solo per i pasti
    # senza piatto_id: conserva la proteina di un pasto fuori archivio.
    proteina_manuale = Column(String(50), nullable=True)
    # Aggiunta dalla migrazione 0004: "pietanza" o "contorno". NULL vale
    # "pietanza": e' il caso dei menu salvati prima dei contorni.
    ruolo = Column(String(20), nullable=True)
    # Aggiunta dalla migrazione 0005: persone di questo pasto se diverse da
    # quelle della settimana (0 = non mangia nessuno). NULL = come la settimana.
    persone = Column(Integer, nullable=True)

    settimana = relationship("SettimanaDB", back_populates="pasti")
    piatto = relationship("PiattoDB")


# --- INGREDIENTI E RICETTE (migrazione 0005) ---
#
# Le foreign key verso il "genitore" (piatto, pasto, lista) hanno ON DELETE
# CASCADE: quando il genitore sparisce, le sue righe le toglie il DATABASE.
# Serve soprattutto a popola_db.py dei laboratori, che cancella piatti e pasti
# salvati senza sapere nulla delle ricette: senza CASCADE quelle DELETE
# fallirebbero per la foreign key.
#
# Di proposito NESSUNA relationship dal genitore verso i figli (niente
# PiattoDB.ricetta): con una relationship caricata, l'ORM al delete del
# genitore metterebbe a NULL la foreign key dei figli invece di lasciar
# lavorare il CASCADE, e la colonna e' NOT NULL.

class IngredienteDB(Base):
    """Catalogo degli ingredienti: un nome, una sola unita' (g, ml, pz)."""

    __tablename__ = "ingredienti"
    id = Column(Integer, primary_key=True, index=True)
    nome = Column(String(100), unique=True, nullable=False)
    unita = Column(String(10), nullable=False)
    dispensa = Column(Boolean, nullable=False)


class IngredientePiattoDB(Base):
    """Una riga della ricetta di un piatto d'archivio, quantita' per una persona."""

    __tablename__ = "piatto_ingredienti"
    __table_args__ = (
        UniqueConstraint("piatto_id", "ingrediente_id", name="uq_piatto_ingrediente"),
    )
    id = Column(Integer, primary_key=True, index=True)
    piatto_id = Column(Integer, ForeignKey("piatti.id", ondelete="CASCADE"), nullable=False)
    ingrediente_id = Column(Integer, ForeignKey("ingredienti.id"), nullable=False)
    # NULL solo per gli ingredienti di dispensa, che non hanno quantita'.
    quantita = Column(Float, nullable=True)

    ingrediente = relationship("IngredienteDB")


class IngredientePastoDB(Base):
    """Una riga della ricetta di un pasto salvato FUORI archivio (id sentinella).

    I pasti scritti a mano non hanno una riga in piatti a cui appoggiare la
    ricetta: si appoggia al pasto stesso. Lo stesso vale per i pasti staccati
    da un piatto modificato o eliminato, che ricevono una copia della ricetta.
    """

    __tablename__ = "pasto_ingredienti"
    __table_args__ = (
        UniqueConstraint("pasto_id", "ingrediente_id", name="uq_pasto_ingrediente"),
    )
    id = Column(Integer, primary_key=True, index=True)
    pasto_id = Column(Integer, ForeignKey("pasti_salvati.id", ondelete="CASCADE"),
                      nullable=False)
    ingrediente_id = Column(Integer, ForeignKey("ingredienti.id"), nullable=False)
    quantita = Column(Float, nullable=True)

    ingrediente = relationship("IngredienteDB")


# --- LISTA DELLA SPESA SALVATA (migrazione 0005) ---

class ListaSpesaDB(Base):
    """La lista della spesa di una settimana: al massimo una (UNIQUE)."""

    __tablename__ = "liste_spesa"
    id = Column(Integer, primary_key=True, index=True)
    settimana_id = Column(Integer, ForeignKey("settimane.id", ondelete="CASCADE"),
                          unique=True, nullable=False)
    # In UTC senza fuso (DateTime di MySQL non lo conserva): chi legge lo
    # riattacca, cosi' il browser lo converte nell'ora locale.
    creata_il = Column(DateTime, nullable=False)


class VoceListaDB(Base):
    """Una riga della lista: testo e numeri COPIATI, nessun riferimento ai piatti.

    E' cio' che rende la lista una fotografia: correggere una ricetta o
    rinominare un ingrediente dopo non la cambia.
    """

    __tablename__ = "voci_lista_spesa"
    id = Column(Integer, primary_key=True, index=True)
    lista_id = Column(Integer, ForeignKey("liste_spesa.id", ondelete="CASCADE"), nullable=False)
    posizione = Column(Integer, nullable=False)
    # "comprare", "dispensa" o "senza_ingredienti" (src/lista_spesa.py).
    sezione = Column(String(20), nullable=False)
    nome = Column(String(255), nullable=False)
    # "comprare": quantita' totale e unita'. "senza_ingredienti": le porzioni
    # in quantita', unita' NULL. "dispensa": entrambe NULL.
    quantita = Column(Float, nullable=True)
    unita = Column(String(10), nullable=True)

# Setup finale dell'engine con l'URL dinamico.
#
# pool_pre_ping: prima di riusare una connessione dal pool, SQLAlchemy manda un
#   ping. MySQL chiude le connessioni inattive dopo wait_timeout (default 8 ore),
#   quindi senza questo un contenitore fermo tutta la notte risponde
#   "MySQL server has gone away" alla prima richiesta del mattino.
# pool_recycle: ricicla le connessioni piu' vecchie di un'ora, prima che sia il
#   server a chiuderle.
# connect_timeout: senza un limite esplicito, un database irraggiungibile tiene
#   appesa la richiesta per la durata del timeout di sistema. Serve soprattutto
#   all'endpoint di readiness, che deve dare una risposta rapida.
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
    connect_args={"connect_timeout": 3},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Iterator[Session]:
    """Fornisce una sessione del database agli endpoint FastAPI.

    E' una "dependency": FastAPI la esegue prima di ogni richiesta, passa il
    valore prodotto da yield all'endpoint, e alla fine della richiesta riprende
    l'esecuzione da dopo lo yield per eseguire il finally.

    Il vantaggio rispetto ad aprire SessionLocal() dentro ogni endpoint e' che
    la chiusura e' garantita in un punto solo, e che nei test si puo'
    sostituire l'intera funzione con app.dependency_overrides[get_db], senza
    toccare ne' l'engine ne' i moduli.

    Regola che ne consegue: chi apre chiude. Gli endpoint e i service ricevono
    una sessione gia' aperta e NON devono chiamare db.close().
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
