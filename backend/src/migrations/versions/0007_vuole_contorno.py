"""Contorno si'/no per ogni piatto.

Revisione: 0007
Precedente: 0006

1. Aggiunge piatti.vuole_contorno: facoltativa, e NULL significa "si'", cioe'
   il comportamento di prima (ogni primo e secondo riceve un contorno).
2. Mette "no" ai 47 piatti del dataset che hanno gia' le verdure (zuppe,
   primi e secondi con verdure), SOLO dove il valore e' ancora NULL: la scelta
   di un utente non viene mai sovrascritta.

Compatibile con la versione precedente (expand): colonna NULLABLE in piu', che
il codice vecchio non conosce e non tocca.

ADOTTA come la 0003 e la 0004: se la colonna c'e' gia' (database creato da
popola_db.py con il modello nuovo) non la ricrea. Serve anche a poterla
rilanciare: in MySQL ogni ALTER TABLE conferma da solo, quindi un errore
durante il punto 2 lascerebbe la colonna gia' creata e la revisione ancora
alla 0006.

L'elenco e' una COPIA CONGELATA: non importa ne' data_piatti.py ne' i modelli.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABELLA = "piatti"
COLONNA = "vuole_contorno"

piatti = sa.table(
    TABELLA,
    sa.column("id", sa.Integer),
    sa.column("nome", sa.String),
    sa.column("proteina", sa.String),
    sa.column(COLONNA, sa.Boolean),
)


def _ha_colonna() -> bool:
    colonne = sa.inspect(op.get_bind()).get_columns(TABELLA)
    return any(c["name"] == COLONNA for c in colonne)


def _togli_contorno(connessione: Connection) -> None:
    # Il confronto dei nomi si fa in Python: la collation di MySQL ignora
    # maiuscole e accenti e prenderebbe anche piatti dell'utente dal nome simile.
    righe = connessione.execute(
        sa.select(piatti.c.id, piatti.c.nome, piatti.c.proteina)
        .where(piatti.c.vuole_contorno.is_(None)))
    da_segnare = [r.id for r in righe if (r.nome, r.proteina) in SENZA_CONTORNO]
    if da_segnare:
        connessione.execute(piatti.update().where(piatti.c.id.in_(da_segnare))
                            .values(vuole_contorno=False))
    print(f"[migrazioni] piatti senza contorno: {len(da_segnare)} segnati")


def upgrade() -> None:
    if not _ha_colonna():
        op.add_column(TABELLA, sa.Column(COLONNA, sa.Boolean(), nullable=True))
    _togli_contorno(op.get_bind())


def downgrade() -> None:
    # batch_alter_table: vedi la 0003 (SQLite non toglie colonne con ALTER).
    if _ha_colonna():
        with op.batch_alter_table(TABELLA) as tabella:
            tabella.drop_column(COLONNA)


# ======================================================== dati congelati

# (nome, proteina): alcuni piatti esistono con piu' proteine.
SENZA_CONTORNO: frozenset[tuple[str, str]] = frozenset({
    # Zuppe (12)
    ("Pasta e fagioli", "legumi"),
    ("Zuppa di legumi", "legumi"),
    ("Zuppa verza e fagioli (farinata) con formaggio", "latticini"),
    ("Minestrone con formaggio", "latticini"),
    ("Minestrina con il formaggio", "latticini"),
    ("Minestra del prete", "uova"),
    ("Tortellini in brodo", "carne rossa"),
    ("Pappa al pomodoro e formaggio", "latticini"),
    ("Vellutata di zucca con formaggio", "latticini"),
    ("Vellutata di porri con formaggio", "latticini"),
    ("Vellutata di patate con formaggio", "latticini"),
    ("Vellutata di zucchine con formaggio", "latticini"),
    # Primi con verdure (18)
    ("Pasta zucchine e gamberetti", "pesce"),
    ("Pasta zucchine e ricotta", "latticini"),
    ("Pasta zafferano, speck e zucchine", "carne rossa"),
    ("Pasta gamberetti zucchine e zafferano", "pesce"),
    ("Pasta pomodoro piselli e formaggio", "latticini"),
    ("Pasta crema di peperoni e ricotta", "latticini"),
    ("Pasta crema di zucchine e burrata", "latticini"),
    ("Risotto agli asparagi e formaggio", "latticini"),
    ("Risotto zucchine e gorgonzola", "latticini"),
    ("Risotto zucchine e gamberetti", "pesce"),
    ("Risotto zucca e gorgonzola", "latticini"),
    ("Risotto zucca e salsiccia", "carne rossa"),
    ("Risotto ai funghi e formaggio", "latticini"),
    ("Risotto ai funghi e salsiccia", "carne rossa"),
    ("Cannelloni ricotta e spinaci", "latticini"),
    ("Ravioli ricotta e spinaci al pomodoro", "latticini"),
    ("Gnocchi porro e gamberi", "pesce"),
    ("Pomodori ripieni di riso", "latticini"),
    # Secondi con verdure (17)
    ("Frittata uova e verdure", "uova"),
    ("Frittata di zucchine", "uova"),
    ("Polpette di zucchine", "latticini"),
    ("Pollo e verdure alla soia", "carne bianca"),
    ("Spiedini di pollo e verdure", "carne bianca"),
    ("Pollo peperoni e cumino", "carne bianca"),
    ("Salsiccia di pollo e fagioli", "legumi"),
    ("Salsiccia di pollo e fagioli", "carne bianca"),
    ("Totani e piselli", "pesce"),
    ("Seppie e piselli", "pesce"),
    ("Polpo e patate", "pesce"),
    ("Zucchine ripiene manzo", "carne rossa"),
    ("Zucchine ripiene pollo", "carne bianca"),
    ("Melanzane alla pizzaiola", "latticini"),
    ("Crepes di spinaci con philadelphia e salmone", "pesce"),
    ("Crepes di spinaci con philadelphia e salmone", "latticini"),
    ("Caprese", "latticini"),
})
