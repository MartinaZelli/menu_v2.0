"""Schema iniziale: le quattro tabelle dei modelli ORM.

Revisione: 0001
Precedente: nessuna

Riproduce esattamente cio' che Base.metadata.create_all() crea oggi (stessi
tipi, indici, vincoli UNIQUE e foreign key): tests/test_migrazioni.py lo
verifica confrontando il risultato con i modelli di src/database.py.

ADOTTA un database gia' esistente: crea solo le tabelle che mancano. Un
database creato da popola_db.py (create_all) passa cosi' alle migrazioni senza
errori "table already exists", e da qui in poi lo schema cambia solo con
nuove revisioni.

Le colonne sono scritte per esteso e NON importate da src/database.py: una
migrazione e' una fotografia. Se domani il modello cambia, questa revisione
deve continuare a creare lo schema di oggi, e la differenza va in una
revisione nuova.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _esiste(tabella: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(tabella)


def upgrade() -> None:
    # L'ordine conta: pasti_salvati ha foreign key verso settimane e piatti.
    if not _esiste("macro"):
        op.create_table(
            "macro",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("proteina", sa.String(50), unique=True),
            sa.Column("frequenza", sa.Integer()),
        )
        op.create_index("ix_macro_id", "macro", ["id"])

    if not _esiste("piatti"):
        op.create_table(
            "piatti",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("nome", sa.String(255)),
            sa.Column("proteina", sa.String(50)),
            sa.Column("stagione", sa.String(50)),
            sa.Column("tempo", sa.Integer()),
            sa.Column("adatto_al_lavoro", sa.Boolean()),
            sa.Column("tipologia", sa.String(50)),
        )
        op.create_index("ix_piatti_id", "piatti", ["id"])

    if not _esiste("settimane"):
        op.create_table(
            "settimane",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("data_inizio", sa.Date(), unique=True),
        )
        op.create_index("ix_settimane_id", "settimane", ["id"])

    if not _esiste("pasti_salvati"):
        op.create_table(
            "pasti_salvati",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("settimana_id", sa.Integer(), sa.ForeignKey("settimane.id")),
            sa.Column("giorno", sa.String(20)),
            sa.Column("momento", sa.String(20)),
            sa.Column("piatto_id", sa.Integer(), sa.ForeignKey("piatti.id")),
            sa.Column("nome_manuale", sa.String(255), nullable=True),
        )
        op.create_index("ix_pasti_salvati_id", "pasti_salvati", ["id"])


def downgrade() -> None:
    # Ordine inverso: prima la tabella che punta alle altre.
    for tabella in ("pasti_salvati", "settimane", "piatti", "macro"):
        if _esiste(tabella):
            op.drop_table(tabella)
