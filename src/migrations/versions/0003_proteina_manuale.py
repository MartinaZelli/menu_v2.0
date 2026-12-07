"""Proteina dei pasti salvati fuori archivio.

Revisione: 0003
Precedente: 0002

Un pasto salvato senza piatto_id (scritto a mano, oppure "staccato" da un
piatto dell'archivio che poi e' stato modificato o eliminato) conservava solo
il nome, in nome_manuale. Con proteina_manuale conserva anche la proteina, e
nello storico mantiene colore e informazione.

Compatibile con la versione precedente (expand): solo una colonna NULLABLE in
piu'. Il codice vecchio, che per qualche secondo gira ancora durante il
rilascio nel cluster, non la conosce e non la tocca; le sue INSERT la lasciano
NULL.

ADOTTA come la 0001: un database creato da popola_db.py con il modello nuovo
ha gia' la colonna (create_all), e un ADD COLUMN cieco fallirebbe con
"duplicate column".
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABELLA = "pasti_salvati"
COLONNA = "proteina_manuale"


def _ha_colonna() -> bool:
    colonne = sa.inspect(op.get_bind()).get_columns(TABELLA)
    return any(c["name"] == COLONNA for c in colonne)


def upgrade() -> None:
    if not _ha_colonna():
        op.add_column(TABELLA, sa.Column(COLONNA, sa.String(50), nullable=True))


def downgrade() -> None:
    # batch_alter_table: SQLite (usato nei test) non sa togliere una colonna
    # con un semplice ALTER, e Alembic in modalita' batch ricrea la tabella.
    # Su MySQL diventa un normale ALTER TABLE ... DROP COLUMN.
    if _ha_colonna():
        with op.batch_alter_table(TABELLA) as tabella:
            tabella.drop_column(COLONNA)
