"""Schemi Pydantic degli ingredienti, delle ricette e della lista della spesa."""
from datetime import date, datetime
from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from src.enums import Unita


def chiave_ingrediente(nome: str) -> str:
    """Nome normalizzato: "Pasta " e "pasta" sono lo stesso ingrediente.

    Stessa regola di _chiave_piatto in src/service.py. La collation di MySQL
    li considera gia' uguali (e rifiuterebbe il secondo per il vincolo UNIQUE),
    SQLite no: normalizzare qui rende il comportamento identico sui due.
    """
    return nome.strip().casefold()


class RigaIngrediente(BaseModel):
    """Una riga di ricetta: ingrediente, unita' e quantita' PER UNA PERSONA.

    Il nome identifica l'ingrediente nel catalogo; se non c'e', il salvataggio
    lo crea con questa unita' e questo flag "dispensa". Se c'e' gia', unita'
    e dispensa sono quelle del catalogo e un'unita' diversa e' un errore.
    """

    nome: str
    unita: Unita
    # gt=0: una quantita' zero o negativa e' sempre un errore di battitura.
    quantita: float | None = Field(default=None, gt=0)
    # Sale, olio, spezie: nella lista finiscono in "controlla in dispensa",
    # senza quantita', quindi la quantita' per loro e' facoltativa.
    dispensa: bool = False

    @field_validator("nome")
    @classmethod
    def nome_non_vuoto(cls, valore: str) -> str:
        pulito = valore.strip()
        if not pulito:
            raise ValueError("il nome dell'ingrediente non puo' essere vuoto")
        return pulito

    @model_validator(mode="after")
    def quantita_se_non_dispensa(self) -> Self:
        if self.quantita is None and not self.dispensa:
            raise ValueError(f"manca la quantita' di \"{self.nome}\"")
        return self


def _senza_ripetizioni(righe: list[RigaIngrediente]) -> list[RigaIngrediente]:
    """Rifiuta una ricetta con lo stesso ingrediente due volte.

    Due righe "pasta" nella stessa ricetta sono quasi certamente un errore, e
    il database le rifiuterebbe comunque (UNIQUE su piatto + ingrediente):
    meglio un 422 chiaro che un 500.
    """
    visti: set[str] = set()
    for riga in righe:
        chiave = chiave_ingrediente(riga.nome)
        if chiave in visti:
            raise ValueError(f"\"{riga.nome}\" compare due volte nella ricetta")
        visti.add(chiave)
    return righe


# Il tipo di una ricetta con il suo controllo: Annotated + AfterValidator e' il
# modo di Pydantic 2 per riusare la stessa validazione in piu' modelli
# (PiattoNelMenu e PiattoCreate) senza ripeterla.
Ricetta = Annotated[list[RigaIngrediente], AfterValidator(_senza_ripetizioni)]


class IngredienteDati(BaseModel):
    """I campi modificabili di una voce del catalogo (pagina Ingredienti)."""

    nome: str
    unita: Unita
    dispensa: bool

    model_config = {"from_attributes": True}

    @field_validator("nome")
    @classmethod
    def nome_non_vuoto(cls, valore: str) -> str:
        pulito = valore.strip()
        if not pulito:
            raise ValueError("il nome dell'ingrediente non puo' essere vuoto")
        return pulito


class Ingrediente(IngredienteDati):
    """Una voce del catalogo, con quante ricette la usano.

    I conteggi servono alla pagina Ingredienti: dicono cosa succede toccando
    una voce, e un ingrediente usato non si puo' eliminare.
    """

    id: int
    # Righe di ricetta di piatti d'archivio e di pasti salvati fuori archivio.
    piatti: int = 0
    pasti: int = 0


class VoceLista(BaseModel):
    """Una riga "da comprare": quantita' totale della settimana, gia' sommata."""

    nome: str
    quantita: float
    unita: Unita


class PastoSenzaIngredienti(BaseModel):
    """Un piatto senza ricetta: compare nella lista come voce unica, con le porzioni."""

    nome: str
    porzioni: int


class ContenutoLista(BaseModel):
    """Le tre sezioni della lista, cosi' come le calcola componi_lista()."""

    comprare: list[VoceLista] = []
    dispensa: list[str] = []
    senza_ingredienti: list[PastoSenzaIngredienti] = []


class ListaSpesa(ContenutoLista):
    """La lista della spesa salvata di una settimana.

    E' una fotografia: nomi e numeri sono copiati al momento della creazione,
    quindi correggere una ricetta dopo non la cambia.
    """

    data_inizio: date
    creata_il: datetime
