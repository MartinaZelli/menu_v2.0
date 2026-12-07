"""Filtro per stagione del generatore: stagione richiesta + piatti generici."""
import random

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.service import ID_SEGNAPOSTO, stagione_compatibile

GIORNI = ["lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"]


@pytest.mark.parametrize(("stagione", "richieste", "atteso"), [
    ("estate", [], True),                 # nessuna richiesta: tutto va bene
    ("inverno", ["inverno"], True),
    ("generico", ["inverno"], True),      # il generico va bene tutto l'anno
    (None, ["inverno"], True),            # stagione mancante: non e' un motivo per escludere
    ("estate", ["inverno"], False),
    ("mezza stagione", ["inverno"], False),
    ("mezza stagione", ["inverno", "mezza stagione"], True),
])
def test_stagione_compatibile(stagione: str | None, richieste: list[str], atteso: bool) -> None:
    assert stagione_compatibile(stagione, richieste) is atteso


def _piatti_del_menu(client: TestClient, corpo: dict[str, object]) -> list[dict[str, object]]:
    tabella = client.post("/menu", json=corpo).json()["tabella"]
    return [p for g in GIORNI for m in ("pranzo", "cena") for p in tabella[g][m]]


def test_menu_invernale_include_i_generici_e_nessun_piatto_fuori_stagione(
    client: TestClient, db_popolato: Session,
) -> None:
    """Prima del fix, con "inverno" restavano solo 10 piatti e uscivano segnaposto "Manca pesce".

    Il dataset ha candidati inverno+generico per ogni proteina, anche adatti al
    lavoro: con i filtri corretti non deve comparire alcun segnaposto. Si
    provano piu' semi perche' la generazione e' casuale.
    """
    stagioni_viste: set[str] = set()
    for seme in range(20):
        random.seed(seme)
        piatti = _piatti_del_menu(client, {"stagioni": ["inverno"]})

        assert all(p["id"] != ID_SEGNAPOSTO for p in piatti), f"segnaposto con seme {seme}"
        stagioni_viste.update(str(p["stagione"]) for p in piatti)

    assert stagioni_viste <= {"inverno", "generico"}
    assert "generico" in stagioni_viste
