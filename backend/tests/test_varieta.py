"""Varieta' del generatore: niente piatti ripetuti o "Manca ..." evitabili."""
import random
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import src.service
from src.database import MacroDB, PastoSalvatoDB, PiattoDB
from src.service import GIORNI, ID_SEGNAPOSTO, MOMENTI, Slot

LUNEDI = "2026-03-02"
Tabella = dict[str, dict[str, list[dict[str, object]]]]


def _menu(client: TestClient, **corpo: object) -> Tabella:
    risposta = client.post("/menu", json={"data_inizio_settimana": LUNEDI, **corpo})
    assert risposta.status_code == 200, risposta.text
    return risposta.json()["tabella"]


def _per_slot(tabella: Tabella, ruolo: str = "pietanza") -> dict[Slot, dict[str, object]]:
    return {f"{g}_{m}": p for g in GIORNI for m in MOMENTI
            for p in tabella[g][m] if p["ruolo"] == ruolo}


def _piatto(nome: str, proteina: str, al_lavoro: bool = True,
            tipologia: str = "unico") -> PiattoDB:
    return PiattoDB(nome=nome, proteina=proteina, stagione="generico", tempo=10,
                    adatto_al_lavoro=al_lavoro, tipologia=tipologia)


def _blocco(piatto: PiattoDB, giorno: str, momento: str,
            ruolo: str = "pietanza") -> dict[str, object]:
    return {"giorno": giorno, "momento": momento, "ruolo": ruolo, "piatto": {
        "id": piatto.id, "nome": piatto.nome, "proteina": piatto.proteina,
        "tempo": piatto.tempo, "adatto_al_lavoro": piatto.adatto_al_lavoro,
        "tipologia": piatto.tipologia, "stagione": piatto.stagione}}


@pytest.fixture
def legami(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Slot, Slot]]:
    """Le coppie di avanzi dell'ultima generazione (dalla risposta non si vedono)."""
    visti: list[tuple[Slot, Slot]] = []
    originale = src.service.abbina_contorni

    def registra(ordine: list[Slot], bisogno: set[Slot],
                 coppie: list[tuple[Slot, Slot]]) -> list[tuple[Slot, ...]]:
        visti[:] = coppie
        return originale(ordine, bisogno, coppie)

    monkeypatch.setattr(src.service, "abbina_contorni", registra)
    return visti


def test_un_piatto_si_ripete_solo_come_avanzo(
    client: TestClient, db_popolato: Session, legami: list[tuple[Slot, Slot]],
) -> None:
    """Con tutto l'archivio a disposizione ci sono sempre piatti nuovi per ogni proteina."""
    con_avanzi = 0
    for seme in range(20):
        random.seed(seme)
        pietanze = _per_slot(_menu(client))
        avanzi = {a for a, _ in legami}
        nomi = Counter(p["nome"] for slot, p in pietanze.items() if slot not in avanzi)
        assert max(nomi.values()) == 1, f"seme {seme}: {nomi.most_common(3)}"
        assert all(pietanze[a]["nome"] == pietanze[b]["nome"] for a, b in legami)
        con_avanzi += bool(legami)
    assert con_avanzi > 0, "gli avanzi devono continuare a esserci"


def test_un_piatto_bloccato_non_viene_riproposto(
    client: TestClient, db_popolato: Session,
) -> None:
    bloccato = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Zuppa di legumi").one()
    for seme in range(20):
        random.seed(seme)
        tabella = _menu(client, pasti_bloccati=[_blocco(bloccato, "sabato", "cena")])
        nomi = [p["nome"] for p in _per_slot(tabella).values()]
        assert nomi.count("Zuppa di legumi") == 1, f"seme {seme}"


def test_se_i_piatti_finiscono_si_ripete(client: TestClient, db: Session) -> None:
    """La varieta' e' una preferenza: con due piatti si riempiono comunque 14 pasti."""
    db.add_all([MacroDB(proteina="pesce", frequenza=14),
                _piatto("Orata", "pesce"), _piatto("Merluzzo", "pesce")])
    db.commit()

    nomi = Counter(p["nome"] for p in _per_slot(_menu(client)).values())

    assert set(nomi) == {"Orata", "Merluzzo"}
    assert nomi.total() == 14


def test_niente_manca_se_un_altra_proteina_ha_un_piatto(
    client: TestClient, db: Session,
) -> None:
    """L'unico pesce non va bene al lavoro: a pranzo si usa altro, a cena il pesce resta."""
    db.add_all([MacroDB(proteina="pesce", frequenza=7), MacroDB(proteina="uova", frequenza=7),
                _piatto("Sushi", "pesce", al_lavoro=False), _piatto("Frittata", "uova")])
    db.commit()

    for seme in range(20):
        random.seed(seme)
        pietanze = _per_slot(_menu(client))
        assert all(p["id"] != ID_SEGNAPOSTO for p in pietanze.values()), f"seme {seme}"
        assert "Sushi" in {p["nome"] for p in pietanze.values()}


def test_una_proteina_a_frequenza_zero_non_fa_da_riserva(
    client: TestClient, db: Session,
) -> None:
    """Zero volte a settimana e' una scelta: meglio il segnaposto."""
    db.add_all([MacroDB(proteina="pesce", frequenza=14),
                MacroDB(proteina="carne rossa", frequenza=0), _piatto("Bollito", "carne rossa")])
    db.commit()

    pietanze = _per_slot(_menu(client))

    assert {p["nome"] for p in pietanze.values()} == {"Manca pesce"}


def test_una_proteina_a_frequenza_zero_non_completa_la_settimana(
    client: TestClient, db: Session,
) -> None:
    """Frequenze che non bastano per 14 pasti: si completa solo con le proteine volute."""
    db.add_all([MacroDB(proteina="pesce", frequenza=7),
                MacroDB(proteina="carne rossa", frequenza=0),
                _piatto("Orata", "pesce"), _piatto("Bollito", "carne rossa")])
    db.commit()

    for seme in range(10):
        random.seed(seme)
        nomi = {p["nome"] for p in _per_slot(_menu(client)).values()}
        assert nomi == {"Orata"}, f"seme {seme}"


def test_con_tutte_le_frequenze_a_zero_restano_i_segnaposto(
    client: TestClient, db: Session,
) -> None:
    db.add_all([MacroDB(proteina="pesce", frequenza=0), _piatto("Orata", "pesce")])
    db.commit()

    pietanze = _per_slot(_menu(client))

    assert len(pietanze) == 14
    assert {p["nome"] for p in pietanze.values()} == {"Manca un piatto"}


def test_blocchi_ripetuti_sullo_stesso_pasto_contano_una_volta(
    client: TestClient, db: Session,
) -> None:
    """Contano i pasti occupati, non i blocchi ricevuti: gli altri 13 restano da riempire."""
    orata = _piatto("Orata", "pesce")
    db.add_all([MacroDB(proteina="pesce", frequenza=14), orata])
    db.commit()
    blocco = _blocco(orata, "lunedi", "cena")
    db.delete(orata)
    db.commit()

    pietanze = _per_slot(_menu(client, pasti_bloccati=[blocco] * 14))

    assert Counter(p["nome"] for p in pietanze.values()) == {"Orata": 1, "Manca pesce": 13}


@pytest.mark.parametrize(("giorno", "momento"), [("lunedì", "cena"), ("lunedi", "merenda")])
def test_un_blocco_su_un_pasto_inesistente_risponde_422(
    client: TestClient, db: Session, giorno: str, momento: str,
) -> None:
    orata = _piatto("Orata", "pesce")
    db.add_all([MacroDB(proteina="pesce", frequenza=14), orata])
    db.commit()

    risposta = client.post("/menu", json={
        "data_inizio_settimana": LUNEDI, "pasti_bloccati": [_blocco(orata, giorno, momento)]})

    assert risposta.status_code == 422


def test_un_contorno_bloccato_non_viene_riproposto(
    client: TestClient, db_popolato: Session,
) -> None:
    contorno = db_popolato.query(PiattoDB).filter(PiattoDB.nome == "Fagiolini").one()
    for seme in range(20):
        random.seed(seme)
        tabella = _menu(client,
                        pasti_bloccati=[_blocco(contorno, "lunedi", "cena", "contorno")])
        nomi = [p["nome"] for p in _per_slot(tabella, "contorno").values()]
        assert nomi.count("Fagiolini") == 1, f"seme {seme}"


def test_salvare_un_menu_con_un_piatto_eliminato_dice_quale(
    client: TestClient, db: Session,
) -> None:
    """Eliminato da un'altra scheda mentre il menu era a video: 409 e nulla di salvato."""
    db.add_all([MacroDB(proteina="pesce", frequenza=14), _piatto("Orata", "pesce")])
    db.commit()
    menu = client.post("/menu", json={"data_inizio_settimana": LUNEDI}).json()
    orata = db.query(PiattoDB).one()
    assert client.delete(f"/menu/elimina-piatto/{orata.id}").status_code == 200

    risposta = client.post("/menu/salva", json=menu)

    assert risposta.status_code == 409
    assert risposta.json()["detail"].count("Orata") == 1
    assert db.query(PastoSalvatoDB).count() == 0
    assert client.get("/menu/settimane").json() == []
