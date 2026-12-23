"""Pagina Ingredienti: elenco con i conteggi, modifica, unione, eliminazione."""
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.database import IngredienteDB, IngredientePiattoDB
from src.service import GIORNI, ID_SEGNAPOSTO


def _crea(client: TestClient, nome: str, ingredienti: list[dict]) -> int:
    risposta = client.post("/menu/aggiungi-piatti", json=[{
        "nome": nome, "proteina": "legumi", "tempo": 20, "adatto_al_lavoro": True,
        "tipologia": "unico", "ingredienti": ingredienti}])
    assert risposta.status_code == 200, risposta.text
    return risposta.json()["ids"][0]


def _catalogo(client: TestClient) -> dict[str, dict]:
    return {i["nome"]: i for i in client.get("/menu/ingredienti").json()}


def _ricetta(client: TestClient, piatto_id: int) -> list[tuple[str, float | None]]:
    return [(r["nome"], r["quantita"])
            for r in client.get("/menu/ricette").json().get(str(piatto_id), [])]


def test_l_elenco_conta_piatti_e_pasti_salvati(client: TestClient, db: Session) -> None:
    _crea(client, "Pasta al pomodoro", [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    _crea(client, "Pasta al pesto", [{"nome": "Pasta", "unita": "g", "quantita": 80}])
    tabella = {g: {"pranzo": [], "cena": []} for g in GIORNI}
    tabella["lunedi"]["cena"] = [{"id": ID_SEGNAPOSTO, "nome": "Pasta a mano", "tempo": 0,
                                  "adatto_al_lavoro": False,
                                  "ingredienti": [{"nome": "Pasta", "unita": "g", "quantita": 90}]}]
    client.post("/menu/salva", json={"data_inizio_settimana": "2026-03-02", "tabella": tabella})

    pasta = _catalogo(client)["Pasta"]

    assert (pasta["piatti"], pasta["pasti"]) == (2, 1)


def test_rinominare_vale_per_tutte_le_ricette(client: TestClient, db: Session) -> None:
    piatto = _crea(client, "Insalata", [{"nome": "Pomodori", "unita": "g", "quantita": 100}])
    voce = _catalogo(client)["Pomodori"]

    risposta = client.put(f"/menu/ingredienti/{voce['id']}",
                          json={"nome": "Pomodoro", "unita": "g", "dispensa": False})

    assert risposta.status_code == 200
    assert _ricetta(client, piatto) == [("Pomodoro", 100)]


def test_rinominare_come_un_altro_ingrediente_risponde_409(
    client: TestClient, db: Session,
) -> None:
    _crea(client, "Insalata", [{"nome": "Pomodori", "unita": "g", "quantita": 100},
                               {"nome": "Pomodoro", "unita": "g", "quantita": 50}])
    voce = _catalogo(client)["Pomodori"]

    risposta = client.put(f"/menu/ingredienti/{voce['id']}",
                          json={"nome": " pomodoro", "unita": "g", "dispensa": False})

    assert risposta.status_code == 409
    assert "Unisci" in risposta.json()["detail"]


def test_unire_sposta_le_ricette_e_somma_i_doppioni(client: TestClient, db: Session) -> None:
    """Piatto con entrambi: quantita' sommate. Piatto con il solo doppione: passa all'altro."""
    entrambi = _crea(client, "Insalata", [{"nome": "Pomodori", "unita": "g", "quantita": 100},
                                          {"nome": "Pomodoro", "unita": "g", "quantita": 50}])
    solo = _crea(client, "Bruschetta", [{"nome": "Pomodori", "unita": "g", "quantita": 30}])
    catalogo = _catalogo(client)

    risposta = client.post(
        f"/menu/ingredienti/{catalogo['Pomodori']['id']}/unisci/{catalogo['Pomodoro']['id']}")

    assert risposta.status_code == 200
    assert risposta.json()["righe_spostate"] == 2
    assert _ricetta(client, entrambi) == [("Pomodoro", 150)]
    assert _ricetta(client, solo) == [("Pomodoro", 30)]
    assert list(_catalogo(client)) == ["Pomodoro"]


def test_unire_unita_diverse_risponde_409(client: TestClient, db: Session) -> None:
    _crea(client, "Frittata", [{"nome": "Uova", "unita": "pz", "quantita": 2},
                               {"nome": "Uovo", "unita": "g", "quantita": 50}])
    catalogo = _catalogo(client)

    risposta = client.post(
        f"/menu/ingredienti/{catalogo['Uovo']['id']}/unisci/{catalogo['Uova']['id']}")

    assert risposta.status_code == 409
    assert db.query(IngredienteDB).count() == 2


def test_unire_un_ingrediente_a_se_stesso_risponde_422(client: TestClient, db: Session) -> None:
    _crea(client, "Pasta", [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    voce = _catalogo(client)["Pasta"]

    assert client.post(f"/menu/ingredienti/{voce['id']}/unisci/{voce['id']}").status_code == 422


def _sale(quantita: float | None = None) -> dict[str, object]:
    return {"nome": "Sale", "unita": "g", "quantita": quantita, "dispensa": True}


def test_togliere_dispensa_con_ricette_senza_quantita_risponde_409(
    client: TestClient, db: Session,
) -> None:
    """Il 409 conta le ricette da completare e lascia tutto com'era."""
    piatto = _crea(client, "Pasta", [_sale()])
    _crea(client, "Riso", [_sale()])
    _crea(client, "Orzo", [_sale(5)])
    voce = _catalogo(client)["Sale"]

    risposta = client.put(f"/menu/ingredienti/{voce['id']}",
                          json={"nome": "Sale fino", "unita": "g", "dispensa": False})

    assert risposta.status_code == 409
    assert "2 piatti e 0 pasti salvati" in risposta.json()["detail"]
    assert _catalogo(client)["Sale"]["dispensa"] is True
    assert _ricetta(client, piatto) == [("Sale", None)]


def test_togliere_dispensa_conta_anche_i_pasti_salvati(client: TestClient, db: Session) -> None:
    tabella = {g: {"pranzo": [], "cena": []} for g in GIORNI}
    tabella["lunedi"]["cena"] = [{"id": ID_SEGNAPOSTO, "nome": "Pasta a mano", "tempo": 0,
                                  "adatto_al_lavoro": False, "ingredienti": [_sale()]}]
    client.post("/menu/salva", json={"data_inizio_settimana": "2026-03-02", "tabella": tabella})
    voce = _catalogo(client)["Sale"]

    risposta = client.put(f"/menu/ingredienti/{voce['id']}",
                          json={"nome": "Sale", "unita": "g", "dispensa": False})

    assert risposta.status_code == 409
    assert "0 piatti e 1 pasti salvati" in risposta.json()["detail"]


def test_togliere_dispensa_si_puo_se_le_quantita_ci_sono(client: TestClient, db: Session) -> None:
    piatto = _crea(client, "Pasta", [_sale(5)])
    voce = _catalogo(client)["Sale"]

    risposta = client.put(f"/menu/ingredienti/{voce['id']}",
                          json={"nome": "Sale", "unita": "g", "dispensa": False})

    assert risposta.status_code == 200
    assert _ricetta(client, piatto) == [("Sale", 5)]


def test_unire_non_lascia_ricette_senza_quantita(client: TestClient, db: Session) -> None:
    """Dispensa senza quantita' -> ingrediente normale: 409, e non si elimina nulla."""
    piatto = _crea(client, "Pasta", [_sale()])
    _crea(client, "Riso", [{"nome": "Sale grosso", "unita": "g", "quantita": 10}])
    catalogo = _catalogo(client)

    risposta = client.post(
        f"/menu/ingredienti/{catalogo['Sale']['id']}/unisci/{catalogo['Sale grosso']['id']}")

    assert risposta.status_code == 409
    assert "1 piatti e 0 pasti salvati" in risposta.json()["detail"]
    assert set(_catalogo(client)) == {"Sale", "Sale grosso"}
    assert _ricetta(client, piatto) == [("Sale", None)]


def test_unire_si_puo_se_la_ricetta_ha_gia_la_quantita_dell_altro(
    client: TestClient, db: Session,
) -> None:
    """La riga senza quantita' confluisce in quella che ce l'ha: non resta nulla di vuoto."""
    piatto = _crea(client, "Pasta", [_sale(),
                                     {"nome": "Sale grosso", "unita": "g", "quantita": 10}])
    catalogo = _catalogo(client)

    risposta = client.post(
        f"/menu/ingredienti/{catalogo['Sale']['id']}/unisci/{catalogo['Sale grosso']['id']}")

    assert risposta.status_code == 200
    assert _ricetta(client, piatto) == [("Sale grosso", 10)]


def test_un_database_gia_rovinato_si_legge_e_si_ripara(client: TestClient, db: Session) -> None:
    """Chi ha tolto "dispensa" con la 1.3.0 deve poter riaprire le pagine e rimetterla."""
    piatto = _crea(client, "Pasta", [_sale()])
    db.query(IngredienteDB).update({IngredienteDB.dispensa: False})
    db.commit()
    voce = _catalogo(client)["Sale"]

    assert client.get("/menu/ricette").status_code == 200
    assert _ricetta(client, piatto) == [("Sale", None)]
    tabella = {g: {"pranzo": [], "cena": []} for g in GIORNI}
    tabella["lunedi"]["cena"] = [{"id": piatto, "nome": "Pasta", "tempo": 20,
                                  "adatto_al_lavoro": True}]
    salvato = client.post("/menu/salva",
                          json={"data_inizio_settimana": "2026-03-02", "tabella": tabella})
    assert salvato.status_code == 200
    assert client.get("/menu/settimane/2026-03-02/lista-spesa").json()["dispensa"] == ["Sale"]

    riparato = client.put(f"/menu/ingredienti/{voce['id']}",
                          json={"nome": "Sale", "unita": "g", "dispensa": True})
    assert riparato.status_code == 200


def test_un_ingrediente_usato_non_si_elimina(client: TestClient, db: Session) -> None:
    _crea(client, "Pasta", [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    voce = _catalogo(client)["Pasta"]

    risposta = client.delete(f"/menu/ingredienti/{voce['id']}")

    assert risposta.status_code == 409
    assert db.query(IngredientePiattoDB).count() == 1


def test_un_ingrediente_non_usato_si_elimina(client: TestClient, db: Session) -> None:
    piatto = _crea(client, "Pasta", [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    client.delete(f"/menu/elimina-piatto/{piatto}")
    voce = _catalogo(client)["Pasta"]

    assert client.delete(f"/menu/ingredienti/{voce['id']}").status_code == 200
    assert db.query(IngredienteDB).count() == 0


def test_ingrediente_inesistente_risponde_404(client: TestClient, db: Session) -> None:
    dati = {"nome": "X", "unita": "g", "dispensa": False}
    assert client.put("/menu/ingredienti/12345", json=dati).status_code == 404
    assert client.delete("/menu/ingredienti/12345").status_code == 404
    assert client.post("/menu/ingredienti/12345/unisci/1").status_code == 404


def test_nel_batch_l_errore_di_ricetta_indica_il_piatto(client: TestClient, db: Session) -> None:
    """Con piu' piatti insieme, il 409 dice di quale piatto e' la ricetta sbagliata."""
    _crea(client, "Pasta", [{"nome": "Pasta", "unita": "g", "quantita": 100}])

    risposta = client.post("/menu/aggiungi-piatti", json=[
        {"nome": "Uno", "tempo": 10, "adatto_al_lavoro": True,
         "ingredienti": [{"nome": "Riso", "unita": "g", "quantita": 80}]},
        {"nome": "Due", "tempo": 10, "adatto_al_lavoro": True,
         "ingredienti": [{"nome": "Sale", "unita": "g", "dispensa": True},
                         {"nome": "pasta", "unita": "ml", "quantita": 100}]},
    ])

    assert risposta.status_code == 409
    dettaglio = risposta.json()["detail"]
    assert (dettaglio["piatto"], dettaglio["ingredienti"]) == (1, [1])
    # Tutto o niente: nessuno dei due piatti, nessun ingrediente nuovo.
    assert [i.nome for i in db.query(IngredienteDB).all()] == ["Pasta"]
