"""Storico dei menu salvati: elenco, dettaglio, eliminazione."""
import random

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.database import PastoSalvatoDB, SettimanaDB
from src.service import ID_SEGNAPOSTO

LUNEDI = "2026-03-02"


def _salva_menu(client: TestClient, data: str) -> dict[str, object]:
    random.seed(0)
    menu = client.post("/menu", json={"data_inizio_settimana": data}).json()
    assert client.post("/menu/salva", json=menu).status_code == 200
    return menu


def test_elenco_vuoto(client: TestClient, db_popolato: Session) -> None:
    risposta = client.get("/menu/settimane")

    assert risposta.status_code == 200
    assert risposta.json() == []


def test_elenco_dalla_settimana_piu_recente(client: TestClient, db_popolato: Session) -> None:
    _salva_menu(client, "2026-03-02")
    _salva_menu(client, "2026-03-16")
    _salva_menu(client, "2026-03-09")

    elenco = client.get("/menu/settimane").json()

    assert [s["data_inizio"] for s in elenco] == ["2026-03-16", "2026-03-09", "2026-03-02"]
    assert all(s["pasti"] == 14 for s in elenco)


def test_dettaglio_restituisce_gli_stessi_piatti_salvati(
    client: TestClient, db_popolato: Session,
) -> None:
    """Il dettaglio ha la stessa forma della generazione, segnaposto manuali compresi."""
    menu = _salva_menu(client, LUNEDI)
    # Un pasto scritto a mano, come fa l'editor del frontend: id sentinella.
    menu["tabella"]["lunedi"]["cena"] = [{
        "id": ID_SEGNAPOSTO, "nome": "Pizza dalla nonna", "proteina": "latticini",
        "tempo": 0, "adatto_al_lavoro": False,
    }]
    assert client.post("/menu/salva", json=menu).status_code == 200

    risposta = client.get(f"/menu/settimane/{LUNEDI}")

    assert risposta.status_code == 200
    letto = risposta.json()
    assert letto["data_inizio_settimana"] == LUNEDI
    for giorno, pasti in menu["tabella"].items():
        for momento in ("pranzo", "cena"):
            nomi_salvati = [p["nome"] for p in pasti[momento]]
            nomi_letti = [p["nome"] for p in letto["tabella"][giorno][momento]]
            assert nomi_letti == nomi_salvati, f"{giorno} {momento}"
    manuale = letto["tabella"]["lunedi"]["cena"][0]
    assert manuale["id"] == ID_SEGNAPOSTO
    assert manuale["proteina"] == "latticini"  # conservata da proteina_manuale (0003)


def test_dettaglio_inesistente_risponde_404(client: TestClient, db_popolato: Session) -> None:
    assert client.get("/menu/settimane/2020-01-06").status_code == 404


def test_data_non_valida_risponde_422(client: TestClient, db_popolato: Session) -> None:
    assert client.get("/menu/settimane/non-una-data").status_code == 422


def test_elimina_settimana(client: TestClient, db_popolato: Session) -> None:
    _salva_menu(client, LUNEDI)

    assert client.delete(f"/menu/settimane/{LUNEDI}").status_code == 200

    assert client.get(f"/menu/settimane/{LUNEDI}").status_code == 404
    assert db_popolato.query(SettimanaDB).count() == 0
    assert db_popolato.query(PastoSalvatoDB).count() == 0


def test_elimina_settimana_inesistente_risponde_404(
    client: TestClient, db_popolato: Session,
) -> None:
    assert client.delete("/menu/settimane/2020-01-06").status_code == 404


def test_settimana_che_parte_di_mercoledi(client: TestClient, db_popolato: Session) -> None:
    """Il giorno di inizio si ricava dalla data, sia nel generato sia nel salvato."""
    menu = _salva_menu(client, "2026-12-09")  # mercoledi'
    assert menu["giorno_inizio_settimana"] == "mercoledì"

    letto = client.get("/menu/settimane/2026-12-09").json()
    assert letto["giorno_inizio_settimana"] == "mercoledì"
