"""Contorni: chi li riceve, come si abbinano a coppie, blocchi, salvataggio."""
import random
from collections import Counter
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import src.service
from src.database import PastoSalvatoDB, PiattoDB, SettimanaDB
from src.piatto import Piatto
from src.service import GIORNI, abbina_contorni, slot_in_ordine, vuole_contorno

ORDINE = slot_in_ordine(GIORNI)
LUNEDI = "2026-03-02"


# --- Regole pure (deterministiche) ------------------------------------------

@pytest.mark.parametrize(("tipologia", "atteso"), [
    ("primo", True), ("secondo", True), ("unico", False), ("contorno", False),
])
def test_vuole_contorno_per_tipologia(tipologia: str, atteso: bool) -> None:
    piatto = Piatto(id=1, nome="x", tempo=10, adatto_al_lavoro=True, tipologia=tipologia)
    assert vuole_contorno(piatto) is atteso


def test_segnaposto_e_pasti_a_mano_non_ricevono_contorno() -> None:
    manuale = Piatto(id=999, nome="Pizza", tempo=0, adatto_al_lavoro=False, tipologia="secondo")
    assert not vuole_contorno(manuale)


def test_tutti_gli_slot_si_abbinano_a_due_a_due() -> None:
    gruppi = abbina_contorni(ORDINE, set(ORDINE), [])

    assert all(len(g) == 2 for g in gruppi)
    assert sorted(s for g in gruppi for s in g) == sorted(ORDINE)
    # Coppie vicine: slot consecutivi, cioe' pranzo + cena dello stesso giorno.
    assert all(ORDINE.index(b) - ORDINE.index(a) == 1 for a, b in gruppi)


def test_pranzo_pranzo_se_la_cena_in_mezzo_non_serve() -> None:
    gruppi = abbina_contorni(ORDINE, {"lunedi_pranzo", "martedi_pranzo"}, [])
    assert gruppi == [("lunedi_pranzo", "martedi_pranzo")]


def test_slot_lontani_restano_singoli() -> None:
    gruppi = abbina_contorni(ORDINE, {"lunedi_pranzo", "mercoledi_pranzo"}, [])
    assert gruppi == [("lunedi_pranzo",), ("mercoledi_pranzo",)]


def test_il_contorno_segue_l_avanzo() -> None:
    """La coppia dell'avanzo ha la precedenza su quella "naturale" pranzo + cena."""
    bisogno = {"lunedi_pranzo", "lunedi_cena", "martedi_pranzo"}
    gruppi = abbina_contorni(ORDINE, bisogno, [("lunedi_pranzo", "martedi_pranzo")])
    assert ("lunedi_pranzo", "martedi_pranzo") in gruppi
    assert ("lunedi_cena",) in gruppi


# --- Generazione completa ------------------------------------------------------

def _menu(client: TestClient, **corpo: object) -> dict[str, dict[str, list[dict[str, object]]]]:
    risposta = client.post("/menu", json={"data_inizio_settimana": LUNEDI, **corpo})
    assert risposta.status_code == 200
    return risposta.json()["tabella"]


def _per_ruolo(pasto: list[dict[str, object]], ruolo: str) -> list[dict[str, object]]:
    return [p for p in pasto if p["ruolo"] == ruolo]


def test_primi_e_secondi_hanno_un_contorno_gli_unici_no(
    client: TestClient, db_popolato: Session,
) -> None:
    for seme in range(10):
        random.seed(seme)
        tabella = _menu(client)
        for giorno in GIORNI:
            for momento in ("pranzo", "cena"):
                pasto = tabella[giorno][momento]
                [pietanza] = _per_ruolo(pasto, "pietanza")
                contorni = _per_ruolo(pasto, "contorno")
                vero_piatto = pietanza["id"] != 999
                atteso = 1 if vero_piatto and pietanza["tipologia"] in ("primo", "secondo") else 0
                assert len(contorni) == atteso, f"{giorno} {momento}, seme {seme}"
                assert all(c["tipologia"] == "contorno" for c in contorni)


def test_i_contorni_si_ripetono_al_massimo_due_volte(
    client: TestClient, db_popolato: Session,
) -> None:
    """Un contorno si prepara una volta e si mangia due: mai tre, e qualche coppia c'e' sempre."""
    for seme in range(10):
        random.seed(seme)
        tabella = _menu(client)
        nomi = Counter(c["nome"] for g in GIORNI for m in ("pranzo", "cena")
                       for c in _per_ruolo(tabella[g][m], "contorno"))
        assert max(nomi.values()) <= 2, f"seme {seme}: {nomi}"
        assert 2 in nomi.values(), f"seme {seme}: nessuna coppia"


def _pasto(tabella: dict[str, dict[str, list[dict[str, object]]]],
           slot: str) -> list[dict[str, object]]:
    giorno, momento = slot.split("_")
    return tabella[giorno][momento]


def test_l_avanzo_ha_lo_stesso_contorno(
    client: TestClient, db_popolato: Session, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le coppie di avanzi create dal generatore ricevono lo stesso contorno.

    Dalla sola risposta non si distingue un avanzo da una pietanza pescata due
    volte per caso: si osservano quindi i "legami" che il generatore passa ad
    abbina_contorni, avvolgendo la funzione vera con una che li registra.
    """
    legami_visti: list[tuple[str, str]] = []
    originale = src.service.abbina_contorni

    def registra(ordine: list[str], bisogno: set[str],
                 legami: list[tuple[str, str]]) -> list[tuple[str, ...]]:
        legami_visti.clear()
        legami_visti.extend(legami)
        return originale(ordine, bisogno, legami)

    monkeypatch.setattr(src.service, "abbina_contorni", registra)

    controllati = 0
    for seme in range(10):
        random.seed(seme)
        tabella = _menu(client)
        for a, b in legami_visti:
            contorni_a = _per_ruolo(_pasto(tabella, a), "contorno")
            contorni_b = _per_ruolo(_pasto(tabella, b), "contorno")
            if contorni_a and contorni_b:
                assert contorni_a[0]["nome"] == contorni_b[0]["nome"], f"{a}/{b}, seme {seme}"
                controllati += 1
    assert controllati > 0, "nessun avanzo nei semi provati: il test non verifica nulla"


def test_tempo_massimo_vale_anche_per_il_contorno(client: TestClient, db_popolato: Session) -> None:
    """Applicato separatamente: 5 minuti per la pietanza e 5 per il contorno."""
    random.seed(0)
    tabella = _menu(client, tempo_massimo=5)
    contorni = [c for g in GIORNI for m in ("pranzo", "cena")
                for c in _per_ruolo(tabella[g][m], "contorno") if c["id"] != 999]
    assert all(c["tempo"] <= 5 for c in contorni)


def test_contorno_bloccato_resta_e_la_pietanza_si_rigenera(
    client: TestClient, db_popolato: Session,
) -> None:
    fagiolini = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Fagiolini").one()
    blocco = {"giorno": "lunedi", "momento": "cena", "ruolo": "contorno", "piatto": {
        "id": fagiolini.id, "nome": fagiolini.nome, "proteina": None, "tempo": fagiolini.tempo,
        "adatto_al_lavoro": True, "tipologia": "contorno", "stagione": "generico"}}

    for seme in range(5):
        random.seed(seme)
        cena = _menu(client, pasti_bloccati=[blocco])["lunedi"]["cena"]
        assert [c["nome"] for c in _per_ruolo(cena, "contorno")] == ["Fagiolini"]
        assert len(_per_ruolo(cena, "pietanza")) == 1


# --- Salvataggio e storico -------------------------------------------------------

def test_il_ruolo_sopravvive_al_salvataggio(client: TestClient, db_popolato: Session) -> None:
    random.seed(0)
    menu = client.post("/menu", json={"data_inizio_settimana": LUNEDI}).json()
    assert client.post("/menu/salva", json=menu).status_code == 200

    letto = client.get(f"/menu/settimane/{LUNEDI}").json()

    for giorno in GIORNI:
        for momento in ("pranzo", "cena"):
            atteso = [(p["nome"], p["ruolo"]) for p in menu["tabella"][giorno][momento]]
            ottenuto = [(p["nome"], p["ruolo"]) for p in letto["tabella"][giorno][momento]]
            assert ottenuto == atteso, f"{giorno} {momento}"
    # L'elenco conta gli slot (14), non le righe salvate (pietanze + contorni).
    assert client.get("/menu/settimane").json()[0]["pasti"] == 14


def test_un_menu_salvato_prima_dei_contorni_si_legge_come_pietanze(
    client: TestClient, db_popolato: Session,
) -> None:
    """ruolo NULL (righe scritte dalla versione precedente) = pietanza."""
    settimana = SettimanaDB(data_inizio=date(2026, 3, 2))
    db_popolato.add(settimana)
    db_popolato.flush()
    db_popolato.add(PastoSalvatoDB(settimana_id=settimana.id, giorno="lunedi",
                                   momento="pranzo", piatto_id=1, ruolo=None))
    db_popolato.commit()

    pranzo = client.get(f"/menu/settimane/{LUNEDI}").json()["tabella"]["lunedi"]["pranzo"]

    assert [p["ruolo"] for p in pranzo] == ["pietanza"]


def test_nessun_contorno_dove_l_utente_lo_ha_tolto(
    client: TestClient, db_popolato: Session,
) -> None:
    """Un secondo bloccato riceverebbe un contorno: con senza_contorno non lo riceve."""
    secondo = db_popolato.query(PiattoDB).filter(PiattoDB.tipologia == "secondo").first()
    blocco = {"giorno": "martedi", "momento": "cena", "piatto": {
        "id": secondo.id, "nome": secondo.nome, "proteina": secondo.proteina,
        "tempo": secondo.tempo, "adatto_al_lavoro": secondo.adatto_al_lavoro,
        "tipologia": "secondo", "stagione": secondo.stagione}}

    for seme in range(5):
        random.seed(seme)
        cena = _menu(client, pasti_bloccati=[blocco],
                     senza_contorno=[{"giorno": "martedi", "momento": "cena"}])["martedi"]["cena"]
        assert [p["ruolo"] for p in cena] == ["pietanza"]
