"""Dati iniziali: i piatti del dataset e le frequenze per proteina.

Revisione: 0002
Precedente: 0001

COPIA CONGELATA di data_piatti.py e di MACRO_DESIDERATE (popola_db.py) al
2026-12-06, 166 piatti. Non importa quei file di proposito: una migrazione
gia' applicata deve restare identica anche quando il dataset cambia. Un piatto
nuovo in futuro = una revisione nuova che inserisce quel piatto.

Inserisce SOLO cio' che manca: i piatti per (nome, proteina), le macro per
proteina. Non aggiorna e non cancella nulla. E' la differenza con
popola_db.py, che allinea il database al dataset e quindi cancella i piatti
aggiunti dall'interfaccia (e fallisce se sono usati in un menu salvato).

Gli id non sono nel dataset congelato: li assegna l'autoincremento. Su un
database vuoto, inserendo in quest'ordine, si ottengono gli stessi 1..166 di
data_piatti.py; su un database adottato un id fisso potrebbe essere gia'
occupato da un piatto dell'utente.

Le tabelle sono descritte con sa.table() e non con i modelli ORM, per lo
stesso motivo della revisione 0001: i modelli cambieranno, questa no.
"""
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

piatti = sa.table(
    "piatti",
    sa.column("nome", sa.String),
    sa.column("proteina", sa.String),
    sa.column("stagione", sa.String),
    sa.column("tempo", sa.Integer),
    sa.column("adatto_al_lavoro", sa.Boolean),
    sa.column("tipologia", sa.String),
)

macro = sa.table(
    "macro",
    sa.column("proteina", sa.String),
    sa.column("frequenza", sa.Integer),
)

MACRO: list[dict[str, Any]] = [
    {"proteina": "legumi", "frequenza": 3},
    {"proteina": "latticini", "frequenza": 4},
    {"proteina": "carne bianca", "frequenza": 4},
    {"proteina": "carne rossa", "frequenza": 1},
    {"proteina": "pesce", "frequenza": 3},
    {"proteina": "uova", "frequenza": 3},
]

PIATTI: list[dict[str, Any]] = [
    {"nome": "Pasta pomodoro e mozzarella", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta pomodoro e tonno", "proteina": "pesce", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta zucchine e gamberetti", "proteina": "pesce", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta zucchine e ricotta", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta al sugo di pesce", "proteina": "pesce", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta al pesto e parmigiano", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Spaghetti alla carbonara light", "proteina": "uova", "stagione": "generico", "tempo": 35, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Gnocchi alla carrettiera", "proteina": "latticini", "stagione": "generico", "tempo": 45, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Ravioli cinesi", "proteina": "carne rossa", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Pasta alle vongole", "proteina": "pesce", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Couscous alle verdure e pollo", "proteina": "carne bianca", "stagione": "estate", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Riso alla cantonese", "proteina": "uova", "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Riso alla cantonese", "proteina": "carne rossa", "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Risotto agli asparagi e formaggio", "proteina": "latticini", "stagione": "mezza stagione", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Insalata di riso con formaggio", "proteina": "latticini", "stagione": "estate", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Insalata di riso con tonno", "proteina": "pesce", "stagione": "estate", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Insalata di riso con prosciutto cotto", "proteina": "carne rossa", "stagione": "estate", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Risotto zafferano e salsiccia", "proteina": "carne rossa", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Risotto zafferano e stracchino", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Risotto zucchine e gorgonzola", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Risotto zucchine e gamberetti", "proteina": "pesce", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Pasta e fagioli", "proteina": "legumi", "stagione": "inverno", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Risotto al pomodoro e formaggio", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Pasta alla puttanesca", "proteina": "pesce", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Risotto zucca e gorgonzola", "proteina": "latticini", "stagione": "mezza stagione", "tempo": 45, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Risotto zucca e salsiccia", "proteina": "carne rossa", "stagione": "mezza stagione", "tempo": 45, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Risotto ai funghi e formaggio", "proteina": "latticini", "stagione": "generico", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Risotto ai funghi e salsiccia", "proteina": "carne rossa", "stagione": "generico", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Risotto al pesce", "proteina": "pesce", "stagione": "generico", "tempo": 70, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Cannelloni ricotta e spinaci", "proteina": "latticini", "stagione": "generico", "tempo": 70, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Zuppa di legumi", "proteina": "legumi", "stagione": "inverno", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Minestrone con formaggio", "proteina": "latticini", "stagione": "inverno", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Vellutata con formaggio", "proteina": "latticini", "stagione": "inverno", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Minestrina con il formaggio", "proteina": "latticini", "stagione": "inverno", "tempo": 15, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Minestra del prete", "proteina": "uova", "stagione": "inverno", "tempo": 15, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Tortellini in brodo", "proteina": "carne rossa", "stagione": "inverno", "tempo": 15, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pappa al pomodoro e formaggio", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Pasta zafferano, speck e zucchine", "proteina": "carne rossa", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta al salmone", "proteina": "pesce", "stagione": "generico", "tempo": 35, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta gamberetti zucchine e zafferano", "proteina": "pesce", "stagione": "generico", "tempo": 40, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta in bianco con il formaggio", "proteina": "latticini", "stagione": "generico", "tempo": 25, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pomodori ripieni di riso", "proteina": "latticini", "stagione": "generico", "tempo": 70, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Zuppa verza e fagioli (farinata) con formaggio", "proteina": "latticini", "stagione": "inverno", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Ravioli ricotta e spinaci al pomodoro", "proteina": "latticini", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "primo"},
    {"nome": "Pasta pomodoro piselli e formaggio", "proteina": "latticini", "stagione": "generico", "tempo": 35, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta pomodorini e stracchino", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta crema di peperoni e ricotta", "proteina": "latticini", "stagione": "generico", "tempo": 70, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Pasta crema di zucchine e burrata", "proteina": "latticini", "stagione": "generico", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Gnocchi porro e gamberi", "proteina": "pesce", "stagione": "generico", "tempo": 40, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Farro pomodoro mozzarella e olive", "proteina": "latticini", "stagione": "estate", "tempo": 45, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Piadina pomodoro mozzarella e crudo", "proteina": "carne rossa", "stagione": "generico", "tempo": 15, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Piadina pomodoro mozzarella e crudo", "proteina": "latticini", "stagione": "generico", "tempo": 15, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Burrito di carne", "proteina": "carne rossa", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Burrito di carne", "proteina": "carne bianca", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Pizza margherita", "proteina": "latticini", "stagione": "generico", "tempo": 15, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Panzanella con formaggio", "proteina": "latticini", "stagione": "estate", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Panzanella con tonno", "proteina": "pesce", "stagione": "estate", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Panzanella con carne", "proteina": "carne bianca", "stagione": "estate", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Fajitas di pollo", "proteina": "carne bianca", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Sushi", "proteina": "pesce", "stagione": "generico", "tempo": 1, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Insalata ceci tonno e olive", "proteina": "pesce", "stagione": "estate", "tempo": 15, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Insalata ceci tonno e olive", "proteina": "legumi", "stagione": "estate", "tempo": 15, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Torta salata ricotta e spinaci", "proteina": "legumi", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "unico"},
    {"nome": "Burrito di pollo bbq", "proteina": "carne bianca", "stagione": "generico", "tempo": 180, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Avocado toast", "proteina": "uova", "stagione": "generico", "tempo": 15, "adatto_al_lavoro": False, "tipologia": "unico"},
    {"nome": "Uova sode", "proteina": "uova", "stagione": "generico", "tempo": 10, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Uova al tegamino", "proteina": "uova", "stagione": "generico", "tempo": 5, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Uova strapazzate", "proteina": "uova", "stagione": "generico", "tempo": 5, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Frittata uova e verdure", "proteina": "uova", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Pollo alle mandorle", "proteina": "carne bianca", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Pollo al limone", "proteina": "carne bianca", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Involtini di pollo feta e prosciutto", "proteina": "carne bianca", "stagione": "generico", "tempo": 35, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Pollo ai ferri", "proteina": "carne bianca", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Pollo alla salvia", "proteina": "carne bianca", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Rolle di pollo in forno", "proteina": "carne bianca", "stagione": "generico", "tempo": 80, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Pollo arrosto", "proteina": "carne bianca", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Sovracosce di pollo arrosto", "proteina": "carne bianca", "stagione": "generico", "tempo": 100, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Pollo e verdure alla soia", "proteina": "carne bianca", "stagione": "generico", "tempo": 35, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Spiedini di pollo e verdure", "proteina": "carne bianca", "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Pollo peperoni e cumino", "proteina": "carne bianca", "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Hamburger di pollo", "proteina": "carne bianca", "stagione": "generico", "tempo": 5, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Salsiccia di pollo", "proteina": "carne bianca", "stagione": "generico", "tempo": 5, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Hamburger di manzo", "proteina": "carne rossa", "stagione": "generico", "tempo": 10, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Panino con hamburger di manzo", "proteina": "carne rossa", "stagione": "generico", "tempo": 15, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Spezzatino di manzo", "proteina": "carne rossa", "stagione": "generico", "tempo": 180, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Roastbeef", "proteina": "carne rossa", "stagione": "generico", "tempo": 80, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpettone", "proteina": "carne bianca", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpettone", "proteina": "carne rossa", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpettone", "proteina": "latticini", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpettone", "proteina": "uova", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Hummus di ceci", "proteina": "legumi", "stagione": "generico", "tempo": 10, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Salsiccia di pollo e fagioli", "proteina": "legumi", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Salsiccia di pollo e fagioli", "proteina": "carne bianca", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Salmone in padella", "proteina": "pesce", "stagione": "generico", "tempo": 20, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Orata al forno", "proteina": "pesce", "stagione": "generico", "tempo": 80, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Merluzzo impanato al forno", "proteina": "pesce", "stagione": "generico", "tempo": 60, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Soute di cozze", "proteina": "pesce", "stagione": "generico", "tempo": 25, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Totani e piselli", "proteina": "pesce", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Polpo e patate", "proteina": "pesce", "stagione": "generico", "tempo": 180, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Tonno in padella", "proteina": "pesce", "stagione": "generico", "tempo": 25, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Polpette di pollo", "proteina": "carne bianca", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpette di manzo", "proteina": "carne rossa", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpette di ricotta", "proteina": "latticini", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpette di pesce", "proteina": "pesce", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Polpette di ceci", "proteina": "legumi", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Pollo al curry", "proteina": "carne bianca", "stagione": "generico", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Vitello tonnato", "proteina": "carne rossa", "stagione": "generico", "tempo": 80, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Calamari ripieni", "proteina": "pesce", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Seppie e piselli", "proteina": "pesce", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Polpette tonno e ricotta", "proteina": "pesce", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Zucchine ripiene manzo", "proteina": "carne rossa", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Zucchine ripiene pollo", "proteina": "carne bianca", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpette di patate", "proteina": "latticini", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Frittata di patate", "proteina": "uova", "stagione": "generico", "tempo": 35, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Frittata di zucchine", "proteina": "uova", "stagione": "generico", "tempo": 35, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Salmone in forno", "proteina": "pesce", "stagione": "generico", "tempo": 40, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Polpo alla luciana", "proteina": "pesce", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Polpette di zucchine", "proteina": "latticini", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Feta in forno", "proteina": "latticini", "stagione": "generico", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Rotolo di frittata farcito", "proteina": "uova", "stagione": "generico", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Rotolo di frittata farcito", "proteina": "latticini", "stagione": "generico", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Rotolo di frittata farcito", "proteina": "carne rossa", "stagione": "generico", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Melanzane alla pizzaiola", "proteina": "latticini", "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Nugget di pollo in forno", "proteina": "carne bianca", "stagione": "generico", "tempo": 50, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Crepes di spinaci con philadelphia e salmone", "proteina": "pesce", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Crepes di spinaci con philadelphia e salmone", "proteina": "latticini", "stagione": "generico", "tempo": 30, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Trippa", "proteina": "carne rossa", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Gamberoni", "proteina": "pesce", "stagione": "generico", "tempo": 35, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Fettine di manzo", "proteina": "carne rossa", "stagione": "generico", "tempo": 10, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Bollito", "proteina": "carne rossa", "stagione": "inverno", "tempo": 180, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Petti di pollo alla senape", "proteina": "carne bianca", "stagione": "generico", "tempo": 80, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Insalata di seppie", "proteina": "pesce", "stagione": "estate", "tempo": 25, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Caprese", "proteina": "latticini", "stagione": "estate", "tempo": 5, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Tomino", "proteina": "latticini", "stagione": "generico", "tempo": 1, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Fiocchi di latte", "proteina": "latticini", "stagione": "estate", "tempo": 1, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Polpette tonno e ricotta", "proteina": "latticini", "stagione": "generico", "tempo": 120, "adatto_al_lavoro": False, "tipologia": "secondo"},
    {"nome": "Bollito", "proteina": "carne bianca", "stagione": "inverno", "tempo": 180, "adatto_al_lavoro": True, "tipologia": "secondo"},
    {"nome": "Zucchine lesse / vapore", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Cavolfiore lesso / vapore", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Broccoli lessi / vapore", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Spinaci", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Piselli", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Fagiolini", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Pomodori", "proteina": None, "stagione": "generico", "tempo": 1, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Purè di patate", "proteina": None, "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Patate lesse / vapore", "proteina": None, "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Patate al forno", "proteina": None, "stagione": "generico", "tempo": 75, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Verdure al forno", "proteina": None, "stagione": "generico", "tempo": 75, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Peperonata", "proteina": None, "stagione": "generico", "tempo": 80, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Zucchine al pomodoro", "proteina": None, "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Zucchine in padella", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Zucchine alla soia", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Zucchine trifolate", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Insalata finocchi e arance", "proteina": None, "stagione": "generico", "tempo": 10, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Verdure gratinate", "proteina": None, "stagione": "generico", "tempo": 80, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Finocchi lessi / vapore", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Asparagi", "proteina": None, "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Verza in padella", "proteina": None, "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Minestrone", "proteina": None, "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Carote lesse", "proteina": None, "stagione": "generico", "tempo": 30, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Carote in padella", "proteina": None, "stagione": "generico", "tempo": 20, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Carote fresche", "proteina": None, "stagione": "generico", "tempo": 5, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Funghi", "proteina": None, "stagione": "generico", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Cavolfiore in padella", "proteina": None, "stagione": "generico", "tempo": 45, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Cavolfiore al forno", "proteina": None, "stagione": "generico", "tempo": 60, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Insalata", "proteina": None, "stagione": "generico", "tempo": 1, "adatto_al_lavoro": True, "tipologia": "contorno"},
]


def upgrade() -> None:
    connessione = op.get_bind()

    presenti = {
        (riga.nome, riga.proteina)
        for riga in connessione.execute(sa.select(piatti.c.nome, piatti.c.proteina))
    }
    nuovi = [p for p in PIATTI if (p["nome"], p["proteina"]) not in presenti]
    if nuovi:
        op.bulk_insert(piatti, nuovi)
    print(f"[migrazioni] piatti: {len(nuovi)} inseriti, {len(PIATTI) - len(nuovi)} gia' presenti")

    proteine = {riga.proteina for riga in connessione.execute(sa.select(macro.c.proteina))}
    nuove = [m for m in MACRO if m["proteina"] not in proteine]
    if nuove:
        op.bulk_insert(macro, nuove)
    print(f"[migrazioni] macro: {len(nuove)} inserite, {len(MACRO) - len(nuove)} gia' presenti")


def downgrade() -> None:
    # Non si annulla di proposito. Questa revisione non sa piu' distinguere
    # i piatti che ha inserito da quelli che c'erano gia' (database adottato)
    # o che l'utente ha modificato: cancellarli per (nome, proteina) potrebbe
    # togliere dati dell'utente, e fallirebbe comunque sui piatti usati in un
    # menu salvato. Il downgrade sotto la 0001 elimina comunque le tabelle.
    pass
