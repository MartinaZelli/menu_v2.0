"""Ruolo del piatto nel pasto: pietanza o contorno.

Revisione: 0004
Precedente: 0003

Con i contorni uno slot (giorno, momento) contiene due righe di pasti_salvati.
Il ruolo va salvato esplicitamente: dedurlo dalla tipologia non basta, perche'
un pasto fuori archivio conserva solo nome e proteina.

Compatibile con la versione precedente (expand): colonna NULLABLE, e NULL
significa "pietanza", cioe' l'unico ruolo che esisteva prima. I menu gia'
salvati restano validi senza riscriverli.

ADOTTA come la 0001 e la 0003: se la colonna c'e' gia' (database creato da
popola_db.py con il modello nuovo) non fa nulla.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABELLA = "pasti_salvati"
COLONNA = "ruolo"


def _ha_colonna() -> bool:
    colonne = sa.inspect(op.get_bind()).get_columns(TABELLA)
    return any(c["name"] == COLONNA for c in colonne)


def upgrade() -> None:
    if not _ha_colonna():
        op.add_column(TABELLA, sa.Column(COLONNA, sa.String(20), nullable=True))


def downgrade() -> None:
    # batch_alter_table: vedi la 0003 (SQLite non toglie colonne con ALTER).
    if _ha_colonna():
        with op.batch_alter_table(TABELLA) as tabella:
            tabella.drop_column(COLONNA)
