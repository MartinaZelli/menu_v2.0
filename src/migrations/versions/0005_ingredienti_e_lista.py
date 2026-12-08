"""Ingredienti, ricette, persone e lista della spesa salvata.

Revisione: 0005
Precedente: 0004

Cinque tabelle nuove e due colonne:
- ingredienti: il catalogo (nome UNIQUE, una sola unita', flag dispensa);
- piatto_ingredienti: la ricetta dei piatti d'archivio;
- pasto_ingredienti: la ricetta dei pasti salvati fuori archivio;
- liste_spesa + voci_lista_spesa: la lista salvata di una settimana;
- settimane.persone e pasti_salvati.persone.

Compatibile con la versione precedente (expand): tabelle che la 1.1.0 non
conosce e colonne NULLABLE. Durante il rolling update il pod vecchio continua
a funzionare sullo schema nuovo.

Le foreign key verso il genitore hanno ON DELETE CASCADE: vedi il commento in
src/database.py (serve a popola_db.py, che cancella piatti e pasti salvati).

ADOTTA come le precedenti: crea solo cio' che manca, quindi un database creato
da popola_db.py con i modelli nuovi passa alle migrazioni senza errori.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (tabella, colonna) aggiunte da questa revisione.
COLONNE_PERSONE = (("settimane", "persone"), ("pasti_salvati", "persone"))


def _esiste(tabella: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(tabella)


def _ha_colonna(tabella: str, colonna: str) -> bool:
    return any(c["name"] == colonna for c in sa.inspect(op.get_bind()).get_columns(tabella))


def _crea_ricetta(tabella: str, genitore: str, colonna: str, vincolo: str) -> None:
    """piatto_ingredienti e pasto_ingredienti hanno la stessa forma."""
    op.create_table(
        tabella,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(colonna, sa.Integer(), sa.ForeignKey(genitore, ondelete="CASCADE"),
                  nullable=False),
        sa.Column("ingrediente_id", sa.Integer(), sa.ForeignKey("ingredienti.id"),
                  nullable=False),
        sa.Column("quantita", sa.Float(), nullable=True),
        sa.UniqueConstraint(colonna, "ingrediente_id", name=vincolo),
    )
    op.create_index(f"ix_{tabella}_id", tabella, ["id"])


def upgrade() -> None:
    for tabella, colonna in COLONNE_PERSONE:
        if not _ha_colonna(tabella, colonna):
            op.add_column(tabella, sa.Column(colonna, sa.Integer(), nullable=True))

    # L'ordine conta: prima le tabelle a cui puntano le foreign key.
    if not _esiste("ingredienti"):
        op.create_table(
            "ingredienti",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("nome", sa.String(100), unique=True, nullable=False),
            sa.Column("unita", sa.String(10), nullable=False),
            sa.Column("dispensa", sa.Boolean(), nullable=False),
        )
        op.create_index("ix_ingredienti_id", "ingredienti", ["id"])

    if not _esiste("piatto_ingredienti"):
        _crea_ricetta("piatto_ingredienti", "piatti.id", "piatto_id", "uq_piatto_ingrediente")

    if not _esiste("pasto_ingredienti"):
        _crea_ricetta("pasto_ingredienti", "pasti_salvati.id", "pasto_id", "uq_pasto_ingrediente")

    if not _esiste("liste_spesa"):
        op.create_table(
            "liste_spesa",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("settimana_id", sa.Integer(),
                      sa.ForeignKey("settimane.id", ondelete="CASCADE"),
                      unique=True, nullable=False),
            sa.Column("creata_il", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_liste_spesa_id", "liste_spesa", ["id"])

    if not _esiste("voci_lista_spesa"):
        op.create_table(
            "voci_lista_spesa",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("lista_id", sa.Integer(),
                      sa.ForeignKey("liste_spesa.id", ondelete="CASCADE"), nullable=False),
            sa.Column("posizione", sa.Integer(), nullable=False),
            sa.Column("sezione", sa.String(20), nullable=False),
            sa.Column("nome", sa.String(255), nullable=False),
            sa.Column("quantita", sa.Float(), nullable=True),
            sa.Column("unita", sa.String(10), nullable=True),
        )
        op.create_index("ix_voci_lista_spesa_id", "voci_lista_spesa", ["id"])


def downgrade() -> None:
    # Ordine inverso: prima le tabelle che puntano alle altre.
    for tabella in ("voci_lista_spesa", "liste_spesa", "pasto_ingredienti",
                    "piatto_ingredienti", "ingredienti"):
        if _esiste(tabella):
            op.drop_table(tabella)
    # batch_alter_table: vedi la 0003 (SQLite non toglie colonne con ALTER).
    for tabella, colonna in COLONNE_PERSONE:
        if _ha_colonna(tabella, colonna):
            with op.batch_alter_table(tabella) as modifica:
                modifica.drop_column(colonna)
