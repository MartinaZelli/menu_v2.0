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
    ("generico", ["inverno"], False),     # il generico entra solo se selezionato
    ("generico", ["inverno", "generico"], True),
    (None, ["generico"], True),           # stagione mancante = generico
    (None, ["inverno"], False),
    ("estate", ["inverno", "generico"], False),
    ("mezza stagione", ["inverno", "mezza stagione"], True),
])
def test_stagione_compatibile(stagione: str | None, richieste: list[str], atteso: bool) -> None:
    assert stagione_compatibile(stagione, richieste) is atteso


def _piatti_del_menu(client: TestClient, corpo: dict[str, object]) -> list[dict[str, object]]:
    """Le sole pietanze: i contorni ignorano la stagione per scelta (sono tutti "generico")."""
    tabella = client.post("/menu", json=corpo).json()["tabella"]
    return [p for g in GIORNI for m in ("pranzo", "cena") for p in tabella[g][m]
            if p["ruolo"] == "pietanza"]


def test_inverno_piu_generico_non_lascia_buchi(client: TestClient, db_popolato: Session) -> None:
    """La selezione proposta d'inverno: inverno + generico.

    Il dataset ha candidati inverno+generico per ogni proteina, anche adatti al
    lavoro: non deve comparire alcun segnaposto "Manca ...". Si provano piu'
    semi perche' la generazione e' casuale.
    """
    stagioni_viste: set[str] = set()
    for seme in range(20):
        random.seed(seme)
        piatti = _piatti_del_menu(client, {"stagioni": ["inverno", "generico"]})

        assert all(p["id"] != ID_SEGNAPOSTO for p in piatti), f"segnaposto con seme {seme}"
        stagioni_viste.update(str(p["stagione"]) for p in piatti)

    assert stagioni_viste <= {"inverno", "generico"}
    assert "generico" in stagioni_viste


def test_solo_inverno_esclude_i_generici(client: TestClient, db_popolato: Session) -> None:
    """Togliendo "generico" restano solo i piatti invernali (e i segnaposto dove mancano)."""
    for seme in range(5):
        random.seed(seme)
        piatti = _piatti_del_menu(client, {"stagioni": ["inverno"]})
        veri = [p for p in piatti if p["id"] != ID_SEGNAPOSTO]
        assert all(p["stagione"] == "inverno" for p in veri)
