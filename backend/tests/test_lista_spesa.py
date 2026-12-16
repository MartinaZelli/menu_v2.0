"""Lista della spesa: il calcolo puro e il ciclo salva / leggi / ricrea."""
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.database import ListaSpesaDB, SettimanaDB, VoceListaDB
from src.enums import Unita
from src.ingredienti import RigaIngrediente
from src.lista_spesa import Occorrenza, componi_lista
from src.service import GIORNI, ID_SEGNAPOSTO

LUNEDI = "2026-03-02"


def _riga(nome: str, quantita: float | None, unita: str = "g",
          dispensa: bool = False) -> RigaIngrediente:
    return RigaIngrediente(nome=nome, unita=Unita(unita), quantita=quantita, dispensa=dispensa)


# --- componi_lista: funzione pura ---------------------------------------------

def test_somma_lo_stesso_ingrediente_fra_piatti_diversi_per_le_persone() -> None:
    lista = componi_lista([
        Occorrenza("Pasta al pomodoro", 2, [_riga("Pasta", 100), _riga("Passata", 150)]),
        Occorrenza("Pasta al pesto", 1, [_riga("pasta", 80), _riga("Pesto", 40)]),
    ])

    assert [(v.nome, v.quantita, v.unita.value) for v in lista.comprare] == [
        ("Passata", 300, "g"), ("Pasta", 280, "g"), ("Pesto", 40, "g")]


def test_un_pasto_a_zero_persone_non_entra() -> None:
    lista = componi_lista([
        Occorrenza("Pasta", 0, [_riga("Pasta", 100)]),
        Occorrenza("Pizza della nonna", 0, []),
    ])

    assert (lista.comprare, lista.senza_ingredienti) == ([], [])


def test_la_dispensa_compare_una_volta_senza_quantita() -> None:
    lista = componi_lista([
        Occorrenza("A", 2, [_riga("Olio", None, "ml", dispensa=True), _riga("Pasta", 100)]),
        Occorrenza("B", 2, [_riga("olio", None, "ml", dispensa=True)]),
    ])

    assert lista.dispensa == ["Olio"]
    assert [v.nome for v in lista.comprare] == ["Pasta"]


def test_i_piatti_senza_ricetta_diventano_voci_uniche_con_le_porzioni() -> None:
    lista = componi_lista([
        Occorrenza("Pizza della nonna", 2, []),
        Occorrenza("pizza della nonna", 1, []),
        Occorrenza("Manca pesce", 2, []),
    ])

    assert [(v.nome, v.porzioni) for v in lista.senza_ingredienti] == [
        ("Manca pesce", 2), ("Pizza della nonna", 3)]


def test_stesso_nome_con_unita_diverse_resta_separato() -> None:
    """Grammi e pezzi non si sommano: meglio due righe che un numero sbagliato."""
    lista = componi_lista([
        Occorrenza("A", 1, [_riga("Uova", 2, "pz")]),
        Occorrenza("B", 1, [_riga("Uova", 50, "g")]),
    ])

    assert [(v.quantita, v.unita.value) for v in lista.comprare] == [(50, "g"), (2, "pz")]


def test_le_somme_sono_arrotondate() -> None:
    lista = componi_lista([Occorrenza("A", 3, [_riga("Limone", 0.1, "pz")])])

    assert lista.comprare[0].quantita == 0.3


# --- Ciclo completo via API ----------------------------------------------------

def _crea_piatto(client: TestClient, nome: str, ingredienti: list[dict]) -> dict[str, object]:
    risposta = client.post("/menu/aggiungi-piatti", json=[{
        "nome": nome, "proteina": "legumi", "tempo": 20, "adatto_al_lavoro": True,
        "tipologia": "unico", "ingredienti": ingredienti}])
    assert risposta.status_code == 200, risposta.text
    piatto_id = risposta.json()["ids"][0]
    return next(p for p in client.get("/menu/elenco-piatti").json() if p["id"] == piatto_id)


def _menu(pasti: dict[tuple[str, str], list[dict]], **altro: object) -> dict[str, object]:
    tabella = {g: {"pranzo": [], "cena": []} for g in GIORNI}
    for (giorno, momento), piatti in pasti.items():
        tabella[giorno][momento] = piatti
    return {"data_inizio_settimana": LUNEDI, "tabella": tabella, **altro}


def _manuale(nome: str, ingredienti: list[dict] | None = None) -> dict[str, object]:
    return {"id": ID_SEGNAPOSTO, "nome": nome, "tempo": 0, "adatto_al_lavoro": False,
            "ingredienti": ingredienti}


def _comprare(client: TestClient) -> dict[str, float]:
    lista = client.get(f"/menu/settimane/{LUNEDI}/lista-spesa").json()
    return {v["nome"]: v["quantita"] for v in lista["comprare"]}


def test_salvare_il_menu_crea_la_lista_con_le_persone_di_ogni_pasto(
    client: TestClient, db: Session,
) -> None:
    """2 persone, ma mercoledi' sera una sola: quel pasto conta per 1."""
    pasta = _crea_piatto(client, "Pasta al pomodoro", [
        {"nome": "Pasta", "unita": "g", "quantita": 100},
        {"nome": "Olio", "unita": "ml", "dispensa": True}])
    menu = _menu({("lunedi", "cena"): [pasta], ("mercoledi", "cena"): [pasta]},
                 persone=2, presenze=[{"giorno": "mercoledi", "momento": "cena", "persone": 1}])

    assert client.post("/menu/salva", json=menu).status_code == 200

    lista = client.get(f"/menu/settimane/{LUNEDI}/lista-spesa").json()
    assert lista["data_inizio"] == LUNEDI
    assert lista["creata_il"].endswith("+00:00") or lista["creata_il"].endswith("Z")
    assert _comprare(client) == {"Pasta": 300}
    assert lista["dispensa"] == ["Olio"]


def test_i_pasti_a_mano_si_sommano_all_archivio_o_restano_voci_uniche(
    client: TestClient, db: Session,
) -> None:
    pasta = _crea_piatto(client, "Pasta al pomodoro",
                         [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    senza_ricetta = _crea_piatto(client, "Piatto ancora da compilare", [])
    menu = _menu({
        ("lunedi", "cena"): [pasta],
        ("martedi", "cena"): [_manuale("Pasta della nonna",
                                       [{"nome": "pasta", "unita": "g", "quantita": 120}])],
        ("giovedi", "cena"): [_manuale("Pizza d'asporto")],
        ("venerdi", "cena"): [senza_ricetta],
    }, persone=1)

    client.post("/menu/salva", json=menu)

    lista = client.get(f"/menu/settimane/{LUNEDI}/lista-spesa").json()
    assert _comprare(client) == {"Pasta": 220}
    assert [(v["nome"], v["porzioni"]) for v in lista["senza_ingredienti"]] == [
        ("Piatto ancora da compilare", 1), ("Pizza d'asporto", 1)]


def test_la_lista_salvata_non_cambia_se_cambia_la_ricetta(
    client: TestClient, db: Session,
) -> None:
    """E' una fotografia: leggerla non ricalcola nulla."""
    pasta = _crea_piatto(client, "Pasta al pomodoro",
                         [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    client.post("/menu/salva", json=_menu({("lunedi", "cena"): [pasta]}, persone=1))

    client.put(f"/menu/modifica-piatto/{pasta['id']}", json={
        **pasta, "ingredienti": [{"nome": "Pasta", "unita": "g", "quantita": 500}]})

    assert _comprare(client) == {"Pasta": 100}


def test_risalvare_il_menu_rigenera_la_lista(client: TestClient, db: Session) -> None:
    pasta = _crea_piatto(client, "Pasta al pomodoro",
                         [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    client.post("/menu/salva", json=_menu({("lunedi", "cena"): [pasta]}, persone=1))

    client.post("/menu/salva", json=_menu({("lunedi", "cena"): [pasta]}, persone=3))

    assert _comprare(client) == {"Pasta": 300}
    assert db.query(ListaSpesaDB).count() == 1


def test_settimana_senza_lista_risponde_404_e_la_si_crea(client: TestClient, db: Session) -> None:
    """Le settimane salvate prima della 1.2.0 non hanno una lista."""
    pasta = _crea_piatto(client, "Pasta al pomodoro",
                         [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    client.post("/menu/salva", json=_menu({("lunedi", "cena"): [pasta]}))
    db.query(ListaSpesaDB).delete()
    db.commit()

    assert client.get(f"/menu/settimane/{LUNEDI}/lista-spesa").status_code == 404
    creata = client.post(f"/menu/settimane/{LUNEDI}/lista-spesa")

    assert creata.status_code == 200
    assert {v["nome"]: v["quantita"] for v in creata.json()["comprare"]} == {"Pasta": 200}
    assert _comprare(client) == {"Pasta": 200}


def test_creare_la_lista_di_una_settimana_inesistente_risponde_404(
    client: TestClient, db: Session,
) -> None:
    assert client.post("/menu/settimane/2020-01-06/lista-spesa").status_code == 404


def test_eliminare_la_settimana_elimina_la_lista(client: TestClient, db: Session) -> None:
    pasta = _crea_piatto(client, "Pasta", [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    client.post("/menu/salva", json=_menu({("lunedi", "cena"): [pasta]}))

    assert client.delete(f"/menu/settimane/{LUNEDI}").status_code == 200

    assert db.query(ListaSpesaDB).count() == 0
    assert db.query(VoceListaDB).count() == 0


def test_unita_sbagliata_in_un_pasto_a_mano_risponde_409_e_non_salva(
    client: TestClient, db: Session,
) -> None:
    _crea_piatto(client, "Pasta", [{"nome": "Pasta", "unita": "g", "quantita": 100}])
    menu = _menu({("lunedi", "cena"): [
        _manuale("Pasta strana", [{"nome": "Pasta", "unita": "ml", "quantita": 100}])]})

    risposta = client.post("/menu/salva", json=menu)

    assert risposta.status_code == 409
    assert risposta.json()["detail"]["ingredienti"] == [0]
    assert client.get(f"/menu/settimane/{LUNEDI}").status_code == 404


def test_persone_presenze_e_ricette_a_mano_tornano_dallo_storico(
    client: TestClient, db: Session,
) -> None:
    menu = _menu({("martedi", "cena"): [_manuale(
        "Lasagne della nonna", [{"nome": "Lasagne", "unita": "g", "quantita": 150}])]},
        persone=3, presenze=[{"giorno": "martedi", "momento": "cena", "persone": 1}])
    client.post("/menu/salva", json=menu)

    letto = client.get(f"/menu/settimane/{LUNEDI}").json()

    assert letto["persone"] == 3
    assert letto["presenze"] == [{"giorno": "martedi", "momento": "cena", "persone": 1}]
    pasto = letto["tabella"]["martedi"]["cena"][0]
    assert [(r["nome"], r["quantita"]) for r in pasto["ingredienti"]] == [("Lasagne", 150)]


def test_le_settimane_vecchie_valgono_per_due_persone(client: TestClient, db: Session) -> None:
    """settimane.persone NULL (salvate prima della 0005) = PERSONE_DEFAULT."""
    client.post("/menu/salva", json=_menu({}))
    db.query(SettimanaDB).update({SettimanaDB.persone: None})
    db.commit()

    assert client.get(f"/menu/settimane/{LUNEDI}").json()["persone"] == 2


def test_persone_fuori_limite_rispondono_422(client: TestClient, db: Session) -> None:
    assert client.post("/menu/salva", json=_menu({}, persone=0)).status_code == 422
    assert client.post("/menu/salva", json=_menu({}, persone=500)).status_code == 422
