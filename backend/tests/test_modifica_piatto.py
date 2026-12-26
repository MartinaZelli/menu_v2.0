"""Modifica di un piatto e distacco dai menu salvati; ordine dei giorni della settimana."""
import random
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.database import PastoSalvatoDB, PiattoDB
from src.service import giorni_dal

LUNEDI = "2026-03-02"


def _collegati(db: Session, piatto: PiattoDB) -> int:
    """Pasti salvati ancora collegati al piatto in archivio."""
    return db.query(PastoSalvatoDB).filter(PastoSalvatoDB.piatto_id == piatto.id).count()


def _dati(piatto: PiattoDB, **modifiche: object) -> dict[str, object]:
    dati: dict[str, object] = {
        "nome": piatto.nome, "proteina": piatto.proteina, "stagione": piatto.stagione,
        "tempo": piatto.tempo, "adatto_al_lavoro": piatto.adatto_al_lavoro,
        "tipologia": piatto.tipologia,
    }
    return {**dati, **modifiche}


def _salva_menu_con(client: TestClient, piatto: PiattoDB) -> None:
    """Salva una settimana che usa il piatto nel pranzo di lunedi'."""
    random.seed(0)
    menu = client.post("/menu", json={"data_inizio_settimana": LUNEDI}).json()
    menu["tabella"]["lunedi"]["pranzo"] = [{"id": piatto.id, **_dati(piatto)}]
    assert client.post("/menu/salva", json=menu).status_code == 200


def test_modifica_aggiorna_l_archivio(client: TestClient, db_popolato: Session) -> None:
    piatto = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Sushi").one()

    risposta = client.put(f"/menu/modifica-piatto/{piatto.id}",
                          json=_dati(piatto, nome="Sushi misto", tempo=45, stagione="estate"))

    assert risposta.status_code == 200
    assert risposta.json()["pasti_staccati"] == 0
    db_popolato.refresh(piatto)
    assert (piatto.nome, piatto.tempo, piatto.stagione) == ("Sushi misto", 45, "estate")


def test_il_menu_salvato_tiene_la_versione_di_prima(
    client: TestClient, db_popolato: Session,
) -> None:
    """Lo storico e' un documento: dopo la modifica mostra ancora il piatto com'era."""
    piatto = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Sushi").one()
    _salva_menu_con(client, piatto)

    risposta = client.put(f"/menu/modifica-piatto/{piatto.id}",
                          json=_dati(piatto, nome="Sushi misto", proteina="uova"))

    assert risposta.json()["pasti_staccati"] == 1
    pranzo = client.get(f"/menu/settimane/{LUNEDI}").json()["tabella"]["lunedi"]["pranzo"][0]
    assert (pranzo["nome"], pranzo["proteina"]) == ("Sushi", "pesce")
    assert _collegati(db_popolato, piatto) == 0


def test_risalvare_senza_modifiche_non_stacca_nulla(
    client: TestClient, db_popolato: Session,
) -> None:
    piatto = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Sushi").one()
    _salva_menu_con(client, piatto)

    risposta = client.put(f"/menu/modifica-piatto/{piatto.id}", json=_dati(piatto))

    assert risposta.json()["pasti_staccati"] == 0
    assert _collegati(db_popolato, piatto) == 1


def test_modifica_verso_un_duplicato_risponde_409(client: TestClient, db_popolato: Session) -> None:
    piatto = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Sushi").one()
    altro = db_popolato.query(PiattoDB).filter(PiattoDB.id != piatto.id).first()

    risposta = client.put(f"/menu/modifica-piatto/{piatto.id}",
                          json=_dati(piatto, nome=altro.nome.upper(), proteina=altro.proteina))

    assert risposta.status_code == 409
    db_popolato.refresh(piatto)
    assert piatto.nome == "Sushi"


def test_modifica_piatto_inesistente_risponde_404(client: TestClient, db_popolato: Session) -> None:
    piatto = db_popolato.query(PiattoDB).first()
    assert client.put("/menu/modifica-piatto/999999", json=_dati(piatto)).status_code == 404


def test_modifica_con_dati_non_validi_risponde_422(
    client: TestClient, db_popolato: Session,
) -> None:
    piatto = db_popolato.query(PiattoDB).first()
    risposta = client.put(f"/menu/modifica-piatto/{piatto.id}", json=_dati(piatto, nome="  "))
    assert risposta.status_code == 422


# --- Spunta "vuole il contorno" ------------------------------------------------

def _sushi_con_spunta(db: Session, scelta: bool | None) -> PiattoDB:
    piatto = db.query(PiattoDB).filter(PiattoDB.nome == "Sushi").one()
    piatto.vuole_contorno = scelta
    db.commit()
    return piatto


@pytest.mark.parametrize("campo", [{}, {"vuole_contorno": None}])
def test_senza_il_campo_la_spunta_non_cambia(
    client: TestClient, db_popolato: Session, campo: dict[str, object],
) -> None:
    piatto = _sushi_con_spunta(db_popolato, False)

    risposta = client.put(f"/menu/modifica-piatto/{piatto.id}",
                          json=_dati(piatto, tempo=45, **campo))

    assert risposta.status_code == 200
    db_popolato.refresh(piatto)
    assert (piatto.tempo, piatto.vuole_contorno) == (45, False)


@pytest.mark.parametrize("scelta", [False, True])
def test_cambiare_solo_la_spunta_non_stacca(
    client: TestClient, db_popolato: Session, scelta: bool,
) -> None:
    piatto = _sushi_con_spunta(db_popolato, not scelta)
    _salva_menu_con(client, piatto)
    collegati = _collegati(db_popolato, piatto)

    risposta = client.put(f"/menu/modifica-piatto/{piatto.id}",
                          json=_dati(piatto, vuole_contorno=scelta))

    assert risposta.json()["pasti_staccati"] == 0
    assert _collegati(db_popolato, piatto) == collegati > 0
    db_popolato.refresh(piatto)
    assert piatto.vuole_contorno is scelta


def test_spunta_e_nome_insieme_staccano_e_aggiornano_entrambi(
    client: TestClient, db_popolato: Session,
) -> None:
    piatto = _sushi_con_spunta(db_popolato, None)
    _salva_menu_con(client, piatto)

    risposta = client.put(f"/menu/modifica-piatto/{piatto.id}",
                          json=_dati(piatto, nome="Sushi misto", vuole_contorno=False))

    assert risposta.json()["pasti_staccati"] == 1
    assert _collegati(db_popolato, piatto) == 0
    db_popolato.refresh(piatto)
    assert (piatto.nome, piatto.vuole_contorno) == ("Sushi misto", False)


# --- Settimana con inizio libero ---------------------------------------------

def test_giorni_dal_segue_il_giorno_di_inizio() -> None:
    assert giorni_dal(date(2026, 3, 2))[0] == "lunedi"
    assert giorni_dal(date(2026, 12, 9)) == [
        "mercoledi", "giovedi", "venerdi", "sabato", "domenica", "lunedi", "martedi"]


def test_pranzi_lavorativi_adatti_anche_con_inizio_di_mercoledi(
    client: TestClient, db_popolato: Session,
) -> None:
    """Con la rotazione dei giorni, i pranzi lun-ven devono restare "adatti al lavoro"."""
    lavorativi = ["lunedi", "martedi", "mercoledi", "giovedi", "venerdi"]
    for seme in range(10):
        random.seed(seme)
        corpo = {"data_inizio_settimana": "2026-12-09"}
        tabella = client.post("/menu", json=corpo).json()["tabella"]
        for giorno in lavorativi:
            pranzo = tabella[giorno]["pranzo"][0]
            assert pranzo["adatto_al_lavoro"] or pranzo["id"] == 999, f"{giorno}, seme {seme}"
