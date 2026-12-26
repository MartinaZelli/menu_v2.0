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


@pytest.mark.parametrize(("scelta", "atteso"), [(None, True), (True, True), (False, False)])
@pytest.mark.parametrize("tipologia", ["primo", "secondo"])
def test_la_spunta_decide_il_contorno(tipologia: str, scelta: bool | None, atteso: bool) -> None:
    piatto = Piatto(id=1, nome="x", tempo=10, adatto_al_lavoro=True, tipologia=tipologia,
                    vuole_contorno=scelta)
    assert vuole_contorno(piatto) is atteso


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
                accompagnato = (pietanza["tipologia"] in ("primo", "secondo")
                                and pietanza["vuole_contorno"] is not False)
                atteso = 1 if vero_piatto and accompagnato else 0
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


# --- La spunta "vuole il contorno" ----------------------------------------------

SLOT_MARTEDI_CENA = {"giorno": "martedi", "momento": "cena"}


def _blocco(piatto: PiattoDB, **modifiche: object) -> dict[str, object]:
    """Il piatto bloccato a martedi' cena come lo manda il client."""
    dati = {"id": piatto.id, "nome": piatto.nome, "proteina": piatto.proteina,
            "tempo": piatto.tempo, "adatto_al_lavoro": piatto.adatto_al_lavoro,
            "tipologia": piatto.tipologia, "stagione": piatto.stagione, **modifiche}
    return {**SLOT_MARTEDI_CENA, "piatto": dati}


def _contorni_di_martedi_cena(client: TestClient, *blocchi: dict[str, object]) -> list[str]:
    cena = _menu(client, pasti_bloccati=list(blocchi))["martedi"]["cena"]
    return [str(c["nome"]) for c in _per_ruolo(cena, "contorno")]


@pytest.mark.parametrize("scelta", [None, True, False])
def test_il_generatore_rispetta_la_spunta_di_tutto_l_archivio(
    client: TestClient, db_popolato: Session, scelta: bool | None,
) -> None:
    """Stessa spunta su tutti i primi e secondi: il risultato non dipende dall'estrazione."""
    db_popolato.query(PiattoDB).filter(PiattoDB.tipologia.in_(["primo", "secondo"])).update(
        {PiattoDB.vuole_contorno: scelta})
    db_popolato.commit()
    random.seed(0)
    tabella = _menu(client)

    pasti = [tabella[g][m] for g in GIORNI for m in ("pranzo", "cena")]
    accompagnabili = [p for p in pasti
                      if _per_ruolo(p, "pietanza")[0]["tipologia"] in ("primo", "secondo")
                      and _per_ruolo(p, "pietanza")[0]["id"] != 999]
    assert accompagnabili
    atteso = 0 if scelta is False else 1
    assert all(len(_per_ruolo(p, "contorno")) == atteso for p in accompagnabili)


@pytest.mark.parametrize("dal_client", [{}, {"vuole_contorno": None}, {"vuole_contorno": True}])
def test_sul_piatto_bloccato_vale_il_no_del_database(
    client: TestClient, db_popolato: Session, dal_client: dict[str, object],
) -> None:
    secondo = db_popolato.query(PiattoDB).filter(PiattoDB.tipologia == "secondo").first()
    secondo.vuole_contorno = False
    db_popolato.commit()

    assert _contorni_di_martedi_cena(client, _blocco(secondo, **dal_client)) == []


def test_sul_piatto_bloccato_un_no_vecchio_del_client_non_vale(
    client: TestClient, db_popolato: Session,
) -> None:
    secondo = db_popolato.query(PiattoDB).filter(PiattoDB.tipologia == "secondo").first()
    secondo.vuole_contorno = True
    db_popolato.commit()

    blocco = _blocco(secondo, vuole_contorno=False)

    assert len(_contorni_di_martedi_cena(client, blocco)) == 1


@pytest.mark.parametrize("id_piatto", [999, 999_999])
def test_fuori_archivio_resta_il_valore_del_client(
    client: TestClient, db_popolato: Session, id_piatto: int,
) -> None:
    """Pasto a mano o piatto non piu' in archivio: il server non ha un valore suo.

    Un piatto d'archivio puo' arrivare ad avere id 999: un pasto a mano non ne
    deve ereditare la spunta.
    """
    # tempo altissimo: il generatore non lo estrae, serve solo come riga d'archivio.
    db_popolato.merge(PiattoDB(id=999, nome="Id del segnaposto", tempo=10_000, vuole_contorno=True))
    db_popolato.commit()
    secondo = db_popolato.query(PiattoDB).filter(PiattoDB.tipologia == "secondo").first()
    blocco = _blocco(secondo, id=id_piatto, vuole_contorno=False)

    cena = _menu(client, pasti_bloccati=[blocco])["martedi"]["cena"]

    [pietanza] = cena
    assert pietanza["vuole_contorno"] is False


def test_un_contorno_bloccato_resta_anche_con_la_spunta_no(
    client: TestClient, db_popolato: Session,
) -> None:
    secondo = db_popolato.query(PiattoDB).filter(PiattoDB.tipologia == "secondo").first()
    secondo.vuole_contorno = False
    db_popolato.commit()
    fagiolini = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Fagiolini").one()

    contorni = _contorni_di_martedi_cena(
        client, _blocco(secondo), {**_blocco(fagiolini), "ruolo": "contorno"})

    assert contorni == ["Fagiolini"]
