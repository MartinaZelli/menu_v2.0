"""Catalogo degli ingredienti e ricette dei piatti: inserimento, modifica, distacco."""
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from data_piatti import PIATTI_DATA
from popola_db import MACRO_DESIDERATE, sincronizza
from src.database import IngredienteDB, IngredientePastoDB, IngredientePiattoDB, PiattoDB
from src.service import ID_SEGNAPOSTO

PASTA = {"nome": "Pasta", "unita": "g", "quantita": 100}
SUGO = {"nome": "Passata di pomodoro", "unita": "g", "quantita": 150}
OLIO = {"nome": "Olio", "unita": "ml", "dispensa": True}


def _piatto(nome: str = "Pasta al pomodoro", ingredienti: list[dict] | None = None,
            **altro: object) -> dict[str, object]:
    piatto: dict[str, object] = {"nome": nome, "proteina": "legumi", "tempo": 20,
                                 "adatto_al_lavoro": True, "tipologia": "primo", **altro}
    if ingredienti is not None:
        piatto["ingredienti"] = ingredienti
    return piatto


def _crea(client: TestClient, piatto: dict[str, object]) -> int:
    risposta = client.post("/menu/aggiungi-piatti", json=[piatto])
    assert risposta.status_code == 200, risposta.text
    return risposta.json()["ids"][0]


def _ricetta(client: TestClient, piatto_id: int) -> list[dict[str, object]]:
    return client.get("/menu/ricette").json().get(str(piatto_id), [])


def test_inserisce_il_piatto_con_la_ricetta(client: TestClient, db: Session) -> None:
    piatto_id = _crea(client, _piatto(ingredienti=[PASTA, SUGO, OLIO]))

    ricetta = _ricetta(client, piatto_id)

    assert [(r["nome"], r["unita"], r["quantita"], r["dispensa"]) for r in ricetta] == [
        ("Pasta", "g", 100, False),
        ("Passata di pomodoro", "g", 150, False),
        ("Olio", "ml", None, True),
    ]
    catalogo = client.get("/menu/ingredienti").json()
    assert [i["nome"] for i in catalogo] == ["Olio", "Passata di pomodoro", "Pasta"]


def test_lo_stesso_ingrediente_si_riusa_senza_maiuscole_e_spazi(
    client: TestClient, db: Session,
) -> None:
    _crea(client, _piatto("Pasta al pesto", [PASTA]))
    _crea(client, _piatto("Pasta e ceci", [{**PASTA, "nome": " pasta "}]))

    assert db.query(IngredienteDB).count() == 1


def test_unita_diversa_da_quella_del_catalogo_risponde_409_e_non_inserisce_nulla(
    client: TestClient, db: Session,
) -> None:
    _crea(client, _piatto("Pasta al pesto", [PASTA]))

    risposta = client.post("/menu/aggiungi-piatti", json=[
        _piatto("Pasta e fagioli", [{"nome": "Fagioli", "unita": "g", "quantita": 80},
                                    {**PASTA, "unita": "ml"}]),
    ])

    assert risposta.status_code == 409
    assert risposta.json()["detail"]["ingredienti"] == [1]
    assert "in g" in risposta.json()["detail"]["messaggio"]
    # Tutto o niente: ne' il piatto ne' l'ingrediente nuovo "Fagioli".
    assert db.query(PiattoDB).count() == 1
    assert db.query(IngredienteDB).count() == 1


def test_quantita_obbligatoria_salvo_per_la_dispensa(client: TestClient, db: Session) -> None:
    risposta = client.post("/menu/aggiungi-piatti",
                           json=[_piatto(ingredienti=[{"nome": "Pasta", "unita": "g"}])])

    assert risposta.status_code == 422


def test_ingrediente_ripetuto_nella_ricetta_risponde_422(client: TestClient, db: Session) -> None:
    risposta = client.post("/menu/aggiungi-piatti",
                           json=[_piatto(ingredienti=[PASTA, {**PASTA, "nome": "PASTA"}])])

    assert risposta.status_code == 422
    assert db.query(PiattoDB).count() == 0


def test_unita_sconosciuta_risponde_422(client: TestClient, db: Session) -> None:
    risposta = client.post("/menu/aggiungi-piatti",
                           json=[_piatto(ingredienti=[{**PASTA, "unita": "oz"}])])

    assert risposta.status_code == 422


def test_la_modifica_sostituisce_la_ricetta(client: TestClient, db: Session) -> None:
    piatto_id = _crea(client, _piatto(ingredienti=[PASTA, SUGO]))

    risposta = client.put(f"/menu/modifica-piatto/{piatto_id}",
                          json=_piatto(ingredienti=[{**PASTA, "quantita": 80}]))

    assert risposta.status_code == 200
    assert [(r["nome"], r["quantita"]) for r in _ricetta(client, piatto_id)] == [("Pasta", 80)]


def test_la_modifica_senza_ingredienti_non_tocca_la_ricetta(
    client: TestClient, db: Session,
) -> None:
    """None = "non toccare": e' cio' che manda chi non conosce il campo."""
    piatto_id = _crea(client, _piatto(ingredienti=[PASTA, SUGO]))

    client.put(f"/menu/modifica-piatto/{piatto_id}", json=_piatto(tempo=25))

    assert len(_ricetta(client, piatto_id)) == 2


def test_aggiungi_piatto_singolo_dei_laboratori_resta_identico(
    client: TestClient, db: Session,
) -> None:
    risposta = client.post("/menu/aggiungi-piatto", json=_piatto())

    assert risposta.status_code == 200
    assert risposta.json() == {"status": "success"}
    assert db.query(IngredientePiattoDB).count() == 0


def test_eliminare_un_piatto_elimina_la_ricetta_ma_non_il_catalogo(
    client: TestClient, db: Session,
) -> None:
    piatto_id = _crea(client, _piatto(ingredienti=[PASTA, SUGO]))

    assert client.delete(f"/menu/elimina-piatto/{piatto_id}").status_code == 200

    assert db.query(IngredientePiattoDB).count() == 0
    assert db.query(IngredienteDB).count() == 2


def test_il_distacco_copia_la_ricetta_nel_menu_salvato(client: TestClient, db: Session) -> None:
    """Rinominato il piatto, il menu salvato tiene nome E ricetta di prima."""
    piatto_id = _crea(client, _piatto(ingredienti=[PASTA, SUGO]))
    piatto = client.get("/menu/elenco-piatti").json()[0]
    menu = {"data_inizio_settimana": "2026-03-02", "tabella": {
        g: {"pranzo": [], "cena": []} for g in
        ("lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica")}}
    menu["tabella"]["lunedi"]["cena"] = [piatto]
    assert client.post("/menu/salva", json=menu).status_code == 200

    client.put(f"/menu/modifica-piatto/{piatto_id}",
               json=_piatto("Pasta al sugo", ingredienti=[{**PASTA, "quantita": 70}]))

    pasto = client.get("/menu/settimane/2026-03-02").json()["tabella"]["lunedi"]["cena"][0]
    assert pasto["id"] == ID_SEGNAPOSTO
    assert pasto["nome"] == "Pasta al pomodoro"
    assert [(r["nome"], r["quantita"]) for r in pasto["ingredienti"]] == [
        ("Pasta", 100), ("Passata di pomodoro", 150)]
    assert db.query(IngredientePastoDB).count() == 2


def test_popola_db_cancella_un_piatto_con_ricetta_senza_errori(
    client: TestClient, db: Session,
) -> None:
    """Il caso dei laboratori: sincronizza() rimuove i piatti assenti dal dataset.

    Senza ON DELETE CASCADE la DELETE fallirebbe sulla foreign key della ricetta.
    """
    sincronizza(db, PIATTI_DATA, MACRO_DESIDERATE)
    _crea(client, _piatto("Piatto dell'utente", [PASTA]))

    sincronizza(db, PIATTI_DATA, MACRO_DESIDERATE)

    assert db.query(PiattoDB).count() == len(PIATTI_DATA)
    assert db.query(IngredientePiattoDB).count() == 0
