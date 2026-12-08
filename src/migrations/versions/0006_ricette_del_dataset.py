"""Ricette dei piatti del dataset, piatti nuovi e due correzioni.

Revisione: 0006
Precedente: 0005

Solo dati, nessuno schema. In ordine:
1. due correzioni del dataset: la "Vellutata con formaggio" diventa "Vellutata
   di zucca con formaggio" (rinominata, non ricreata: i menu salvati che la
   usano restano collegati) e la "Torta salata ricotta e spinaci" passa da
   legumi a latticini (era un errore);
2. i piatti nuovi: tre vellutate con formaggio e quattro vellutate contorno;
3. il catalogo degli ingredienti usati dalle ricette;
4. le ricette, SOLO per i piatti che non ne hanno ancora una: una ricetta
   scritta o corretta dall'utente dalla pagina non viene mai sovrascritta.

COPIA CONGELATA delle ricette approvate dall'utente il 2026-12-08 (bozza in
bozze_ricette/ricette.py). Non importa ne' quella bozza ne' data_piatti.py ne'
i modelli, come le revisioni precedenti: una migrazione gia' applicata deve
restare identica anche quando quei file cambiano.

Come la 0002 inserisce solo cio' che manca. Le eccezioni sono mirate:
- se dopo una correzione esistono sia il piatto vecchio sia quello nuovo
  (database creato da popola_db.py col dataset nuovo e poi adottato: la 0002
  ha appena reinserito il vecchio), il vecchio si elimina, ma solo se nessun
  menu salvato lo usa;
- un ingrediente che l'utente ha gia' nel catalogo con un'altra unita' o un
  altro flag dispensa NON viene toccato: le ricette che lo usano si saltano
  (lo dice il log) e l'utente le compila dalla pagina. Riusarlo darebbe
  quantita' sbagliate nella lista della spesa.
"""
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

piatti = sa.table(
    "piatti",
    sa.column("id", sa.Integer),
    sa.column("nome", sa.String),
    sa.column("proteina", sa.String),
    sa.column("stagione", sa.String),
    sa.column("tempo", sa.Integer),
    sa.column("adatto_al_lavoro", sa.Boolean),
    sa.column("tipologia", sa.String),
)

pasti_salvati = sa.table("pasti_salvati", sa.column("piatto_id", sa.Integer))

ingredienti = sa.table(
    "ingredienti",
    sa.column("id", sa.Integer),
    sa.column("nome", sa.String),
    sa.column("unita", sa.String),
    sa.column("dispensa", sa.Boolean),
)

piatto_ingredienti = sa.table(
    "piatto_ingredienti",
    sa.column("piatto_id", sa.Integer),
    sa.column("ingrediente_id", sa.Integer),
    sa.column("quantita", sa.Float),
)

Chiave = tuple[str, str | None]


def _chiave_ingrediente(nome: str) -> str:
    """Stessa regola di src/ingredienti.py, copiata per non importare l'app."""
    return nome.strip().casefold()


def _piatti(connessione: Connection) -> dict[Chiave, int]:
    righe = connessione.execute(sa.select(piatti.c.id, piatti.c.nome, piatti.c.proteina))
    return {(r.nome, r.proteina): r.id for r in righe}


def _usato_in_un_menu(connessione: Connection, piatto_id: int) -> bool:
    conta = sa.select(sa.func.count()).where(pasti_salvati.c.piatto_id == piatto_id)
    return connessione.execute(conta).scalar_one() > 0


def _correggi(connessione: Connection) -> None:
    for vecchia, nuova in CORREZIONI:
        presenti = _piatti(connessione)
        if vecchia not in presenti:
            continue
        id_vecchio = presenti[vecchia]
        if nuova not in presenti:
            connessione.execute(piatti.update().where(piatti.c.id == id_vecchio)
                                .values(nome=nuova[0], proteina=nuova[1]))
            print(f"[migrazioni] {vecchia} diventa {nuova}")
        elif not _usato_in_un_menu(connessione, id_vecchio):
            connessione.execute(piatti.delete().where(piatti.c.id == id_vecchio))
            print(f"[migrazioni] {vecchia} eliminato: c'e' gia' {nuova}")
        else:
            print(f"[migrazioni] {vecchia} lasciato: e' usato in un menu salvato")


def _inserisci_piatti(connessione: Connection) -> None:
    presenti = _piatti(connessione)
    nuovi = [p for p in PIATTI_NUOVI if (p["nome"], p["proteina"]) not in presenti]
    if nuovi:
        op.bulk_insert(piatti, nuovi)
    print(f"[migrazioni] piatti nuovi: {len(nuovi)} inseriti")


def _catalogo(connessione: Connection) -> dict[str, tuple[int, str, bool]]:
    """Nome normalizzato -> (id, unita', dispensa) degli ingredienti presenti."""
    righe = connessione.execute(sa.select(ingredienti))
    return {_chiave_ingrediente(r.nome): (r.id, r.unita, r.dispensa) for r in righe}


def _inserisci_ingredienti(connessione: Connection) -> None:
    presenti = _catalogo(connessione)
    nuovi = [{"nome": nome, "unita": unita, "dispensa": dispensa}
             for nome, unita, dispensa in INGREDIENTI
             if _chiave_ingrediente(nome) not in presenti]
    if nuovi:
        op.bulk_insert(ingredienti, nuovi)
    print(f"[migrazioni] ingredienti: {len(nuovi)} inseriti, "
          f"{len(INGREDIENTI) - len(nuovi)} gia' presenti")


def _incoerenti(catalogo: dict[str, tuple[int, str, bool]]) -> set[str]:
    """Ingredienti gia' presenti con un'unita' o un flag dispensa diversi."""
    attesi = {_chiave_ingrediente(n): (u, d) for n, u, d in INGREDIENTI}
    return {chiave for chiave, (_, unita, dispensa) in catalogo.items()
            if chiave in attesi and (unita, bool(dispensa)) != attesi[chiave]}


def _inserisci_ricette(connessione: Connection) -> None:
    presenti = _piatti(connessione)
    catalogo = _catalogo(connessione)
    incoerenti = _incoerenti(catalogo)
    con_ricetta = set(connessione.execute(
        sa.select(piatto_ingredienti.c.piatto_id).distinct()).scalars())

    righe: list[dict[str, Any]] = []
    compilati = 0
    for nome, proteine, ricetta in RICETTE:
        conflitti = sorted(n for n, _ in ricetta if _chiave_ingrediente(n) in incoerenti)
        if conflitti:
            print(f"[migrazioni] ricetta di {nome} saltata: {', '.join(conflitti)} "
                  f"ha un'altra unita' nel catalogo")
            continue
        for proteina in proteine:
            piatto_id = presenti.get((nome, proteina))
            if piatto_id is None or piatto_id in con_ricetta:
                continue
            righe += [{"piatto_id": piatto_id,
                       "ingrediente_id": catalogo[_chiave_ingrediente(n)][0],
                       "quantita": quantita} for n, quantita in ricetta]
            compilati += 1
    if righe:
        op.bulk_insert(piatto_ingredienti, righe)
    print(f"[migrazioni] ricette: {compilati} piatti compilati")


def upgrade() -> None:
    connessione = op.get_bind()
    _correggi(connessione)
    _inserisci_piatti(connessione)
    _inserisci_ingredienti(connessione)
    _inserisci_ricette(connessione)


def downgrade() -> None:
    # Non si annulla di proposito, come la 0002: questa revisione non sa piu'
    # distinguere le ricette e i piatti che ha inserito da quelli che l'utente
    # ha scritto o corretto dopo. Il downgrade della 0005 elimina comunque le
    # tabelle di ingredienti e ricette.
    pass


# ======================================================== dati congelati

# (piatto com'era, piatto com'e' ora), per (nome, proteina).
CORREZIONI: list[tuple[Chiave, Chiave]] = [
    (("Vellutata con formaggio", "latticini"),
     ("Vellutata di zucca con formaggio", "latticini")),
    (("Torta salata ricotta e spinaci", "legumi"),
     ("Torta salata ricotta e spinaci", "latticini")),
]

# Senza id: li assegna l'autoincremento, come nella 0002. Su un database
# vuoto, inseriti in quest'ordine, diventano 167..173 come in data_piatti.py.
PIATTI_NUOVI: list[dict[str, Any]] = [
    {"nome": "Vellutata di porri con formaggio", "proteina": "latticini", "stagione": "inverno", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Vellutata di patate con formaggio", "proteina": "latticini", "stagione": "inverno", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Vellutata di zucchine con formaggio", "proteina": "latticini", "stagione": "generico", "tempo": 45, "adatto_al_lavoro": False, "tipologia": "primo"},
    {"nome": "Vellutata di zucca", "proteina": None, "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Vellutata di porri", "proteina": None, "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Vellutata di patate", "proteina": None, "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "contorno"},
    {"nome": "Vellutata di zucchine", "proteina": None, "stagione": "generico", "tempo": 40, "adatto_al_lavoro": True, "tipologia": "contorno"},
]

# (nome, unita', dispensa)
INGREDIENTI: list[tuple[str, str, bool]] = [
    ('Acciughe', 'g', False),
    ('Aceto', 'ml', True),
    ('Aglio', 'pz', True),
    ('Arance', 'pz', False),
    ('Asparagi', 'g', False),
    ('Avocado', 'pz', False),
    ('Basilico', 'g', True),
    ('Besciamella', 'ml', False),
    ('Broccoli', 'g', False),
    ('Brodo di carne', 'ml', False),
    ('Brodo vegetale', 'ml', False),
    ('Burrata', 'g', False),
    ('Burro', 'g', True),
    ('Calamari', 'g', False),
    ('Cannelloni', 'g', False),
    ('Capperi', 'g', True),
    ('Carota', 'g', False),
    ('Cavolfiore', 'g', False),
    ('Ceci lessati', 'g', False),
    ('Cetriolo', 'g', False),
    ('Cipolla', 'g', False),
    ('Condiriso', 'g', False),
    ('Corn flakes', 'g', False),
    ('Couscous', 'g', False),
    ('Cozze', 'g', False),
    ('Cumino', 'g', True),
    ('Curry', 'g', True),
    ('Ditalini', 'g', False),
    ('Emmental', 'g', False),
    ('Fagioli borlotti lessati', 'g', False),
    ('Fagioli cannellini lessati', 'g', False),
    ('Fagioli rossi lessati', 'g', False),
    ('Fagiolini surgelati', 'g', False),
    ('Farina', 'g', True),
    ('Farina di mais', 'g', False),
    ('Farro', 'g', False),
    ('Feta', 'g', False),
    ('Fettine di manzo', 'g', False),
    ('Finocchi', 'g', False),
    ('Fiocchi di latte', 'g', False),
    ('Funghi surgelati', 'g', False),
    ('Gamberetti surgelati', 'g', False),
    ('Gamberoni', 'g', False),
    ('Girello di vitello', 'g', False),
    ('Gnocchi di patate', 'g', False),
    ('Gorgonzola', 'g', False),
    ('Hamburger di manzo', 'g', False),
    ('Hamburger di pollo', 'g', False),
    ('Impasto per pizza', 'g', False),
    ('Insalata', 'g', False),
    ('Latte', 'ml', False),
    ('Lenticchie lessate', 'g', False),
    ('Lime', 'pz', False),
    ('Limone', 'pz', False),
    ('Macinato di manzo magro', 'g', False),
    ('Macinato di pollo', 'g', False),
    ('Maionese light', 'g', False),
    ('Mandorle', 'g', False),
    ('Manzo da bollito', 'g', False),
    ('Manzo per roastbeef', 'g', False),
    ('Manzo per spezzatino', 'g', False),
    ('Melanzane', 'g', False),
    ('Merluzzo', 'g', False),
    ('Minestrone surgelato', 'g', False),
    ('Misto mare surgelato', 'g', False),
    ('Mozzarella', 'g', False),
    ('Noce moscata', 'g', True),
    ('Olio EVO', 'ml', True),
    ('Olive', 'g', False),
    ('Orata', 'pz', False),
    ('Origano', 'g', True),
    ('Pane integrale', 'g', False),
    ('Pane raffermo', 'g', False),
    ('Pangrattato', 'g', True),
    ('Panino per hamburger', 'pz', False),
    ('Panna da cucina', 'ml', False),
    ('Paprika', 'g', True),
    ('Parmigiano grattugiato', 'g', False),
    ('Passata di pomodoro', 'g', False),
    ('Pasta', 'g', False),
    ('Pasta sfoglia', 'pz', False),
    ('Patate', 'g', False),
    ('Pecorino grattugiato', 'g', False),
    ('Pepe', 'g', True),
    ('Peperoncino', 'g', True),
    ('Peperoni', 'g', False),
    ('Pesto', 'g', False),
    ('Petto di pollo', 'g', False),
    ('Philadelphia', 'g', False),
    ('Piadina', 'pz', False),
    ('Piselli surgelati', 'g', False),
    ('Pollo intero', 'g', False),
    ('Polpo', 'g', False),
    ('Pomodori', 'g', False),
    ('Pomodori da riso', 'g', False),
    ('Pomodori pelati', 'g', False),
    ('Pomodorini', 'g', False),
    ('Porro', 'g', False),
    ('Prezzemolo', 'g', True),
    ('Prosciutto cotto', 'g', False),
    ('Prosciutto crudo', 'g', False),
    ('Ravioli cinesi surgelati', 'g', False),
    ('Ravioli ricotta e spinaci', 'g', False),
    ('Ricotta', 'g', False),
    ('Riso', 'g', False),
    ('Riso Carnaroli', 'g', False),
    ('Rosmarino', 'g', True),
    ('Sale', 'g', True),
    ('Salmone affumicato', 'g', False),
    ('Salmone fresco', 'g', False),
    ('Salsa barbecue', 'g', False),
    ('Salsa di soia', 'ml', True),
    ('Salsiccia', 'g', False),
    ('Salsiccia di pollo', 'g', False),
    ('Salvia', 'g', True),
    ('Scamorza', 'g', False),
    ('Sedano', 'g', False),
    ('Senape', 'g', True),
    ('Seppie', 'g', False),
    ('Sovracosce di pollo', 'g', False),
    ('Spaghetti', 'g', False),
    ('Speck', 'g', False),
    ('Spinaci surgelati', 'g', False),
    ('Stracchino', 'g', False),
    ('Sugo al pomodoro', 'g', False),
    ('Sushi', 'pz', False),
    ('Tahina', 'g', False),
    ('Tempestine', 'g', False),
    ('Tomino', 'pz', False),
    ('Tonno al naturale', 'g', False),
    ('Tonno fresco', 'g', False),
    ('Tortellini', 'g', False),
    ('Tortillas', 'pz', False),
    ('Totani', 'g', False),
    ('Trippa', 'g', False),
    ('Uova', 'pz', False),
    ('Verza', 'g', False),
    ('Vongole', 'g', False),
    ('Yogurt greco 0%', 'g', False),
    ('Zafferano', 'g', True),
    ('Zucca', 'g', False),
    ('Zucchine', 'g', False),
]

# (nome del piatto, proteine dei piatti con quel nome, righe); quantita'
# per una persona, None = dispensa
RICETTE: list[tuple[str, tuple[str | None, ...], tuple[tuple[str, float | None], ...]]] = [
    ('Pasta pomodoro e mozzarella', ('latticini',), (
        ('Pasta', 80),
        ('Sugo al pomodoro', 80),
        ('Mozzarella', 100),
        ('Olio EVO', None),
        ('Basilico', None),
    )),
    ('Pasta pomodoro e tonno', ('pesce',), (
        ('Pasta', 80),
        ('Sugo al pomodoro', 80),
        ('Tonno al naturale', 120),
        ('Olio EVO', None),
    )),
    ('Pasta zucchine e gamberetti', ('pesce',), (
        ('Pasta', 80),
        ('Zucchine', 150),
        ('Gamberetti surgelati', 200),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Sale', None),
    )),
    ('Pasta zucchine e ricotta', ('latticini',), (
        ('Pasta', 80),
        ('Zucchine', 150),
        ('Ricotta', 150),
        ('Parmigiano grattugiato', 10),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Pasta al sugo di pesce', ('pesce',), (
        ('Pasta', 80),
        ('Misto mare surgelato', 200),
        ('Sugo al pomodoro', 80),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
    )),
    ('Pasta al pesto e parmigiano', ('latticini',), (
        ('Pasta', 80),
        ('Pesto', 30),
        ('Parmigiano grattugiato', 30),
    )),
    ('Spaghetti alla carbonara light', ('uova',), (
        ('Spaghetti', 80),
        ('Uova', 1.5),
        ('Speck', 10),
        ('Pepe', None),
        ('Sale', None),
    )),
    ('Gnocchi alla carrettiera', ('latticini',), (
        ('Gnocchi di patate', 180),
        ('Sugo al pomodoro', 80),
        ('Pecorino grattugiato', 30),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Peperoncino', None),
        ('Prezzemolo', None),
    )),
    ('Ravioli cinesi', ('carne rossa',), (
        ('Ravioli cinesi surgelati', 200),
        ('Salsa di soia', None),
    )),
    ('Pasta alle vongole', ('pesce',), (
        ('Spaghetti', 80),
        ('Vongole', 400),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
        ('Peperoncino', None),
    )),
    ('Couscous alle verdure e pollo', ('carne bianca',), (
        ('Couscous', 80),
        ('Brodo vegetale', 100),
        ('Petto di pollo', 175),
        ('Zucchine', 100),
        ('Peperoni', 80),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Riso alla cantonese', ('uova', 'carne rossa'), (
        ('Riso', 80),
        ('Uova', 1),
        ('Prosciutto cotto', 30),
        ('Piselli surgelati', 50),
        ('Olio EVO', None),
        ('Salsa di soia', None),
    )),
    ('Risotto agli asparagi e formaggio', ('latticini',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Asparagi', 150),
        ('Cipolla', 30),
        ('Parmigiano grattugiato', 30),
        ('Stracchino', 40),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Insalata di riso con formaggio', ('latticini',), (
        ('Riso', 80),
        ('Condiriso', 60),
        ('Emmental', 60),
        ('Olio EVO', None),
    )),
    ('Insalata di riso con tonno', ('pesce',), (
        ('Riso', 80),
        ('Condiriso', 60),
        ('Tonno al naturale', 120),
        ('Uova', 1),
        ('Olio EVO', None),
    )),
    ('Insalata di riso con prosciutto cotto', ('carne rossa',), (
        ('Riso', 80),
        ('Condiriso', 60),
        ('Prosciutto cotto', 100),
        ('Olio EVO', None),
    )),
    ('Risotto zafferano e salsiccia', ('carne rossa',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Salsiccia', 50),
        ('Cipolla', 30),
        ('Parmigiano grattugiato', 20),
        ('Zafferano', None),
        ('Burro', None),
        ('Sale', None),
    )),
    ('Risotto zafferano e stracchino', ('latticini',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Stracchino', 60),
        ('Cipolla', 30),
        ('Parmigiano grattugiato', 20),
        ('Zafferano', None),
        ('Sale', None),
    )),
    ('Risotto zucchine e gorgonzola', ('latticini',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Zucchine', 150),
        ('Gorgonzola', 50),
        ('Cipolla', 30),
        ('Parmigiano grattugiato', 20),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Risotto zucchine e gamberetti', ('pesce',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Zucchine', 150),
        ('Gamberetti surgelati', 200),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Pasta e fagioli', ('legumi',), (
        ('Ditalini', 80),
        ('Fagioli borlotti lessati', 200),
        ('Passata di pomodoro', 50),
        ('Carota', 30),
        ('Cipolla', 30),
        ('Sedano', 20),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Risotto al pomodoro e formaggio', ('latticini',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Sugo al pomodoro', 100),
        ('Parmigiano grattugiato', 30),
        ('Stracchino', 40),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Pasta alla puttanesca', ('pesce',), (
        ('Spaghetti', 80),
        ('Sugo al pomodoro', 80),
        ('Tonno al naturale', 80),
        ('Acciughe', 10),
        ('Olive', 20),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Capperi', None),
        ('Peperoncino', None),
    )),
    ('Risotto zucca e gorgonzola', ('latticini',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Zucca', 150),
        ('Gorgonzola', 50),
        ('Cipolla', 30),
        ('Parmigiano grattugiato', 20),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Risotto zucca e salsiccia', ('carne rossa',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Zucca', 150),
        ('Salsiccia', 50),
        ('Cipolla', 30),
        ('Parmigiano grattugiato', 20),
        ('Olio EVO', None),
        ('Burro', None),
        ('Sale', None),
    )),
    ('Risotto ai funghi e formaggio', ('latticini',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Funghi surgelati', 150),
        ('Cipolla', 30),
        ('Parmigiano grattugiato', 30),
        ('Stracchino', 40),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
    )),
    ('Risotto ai funghi e salsiccia', ('carne rossa',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Funghi surgelati', 150),
        ('Salsiccia', 50),
        ('Cipolla', 30),
        ('Parmigiano grattugiato', 20),
        ('Olio EVO', None),
        ('Prezzemolo', None),
    )),
    ('Risotto al pesce', ('pesce',), (
        ('Riso Carnaroli', 80),
        ('Brodo vegetale', 300),
        ('Misto mare surgelato', 200),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
    )),
    ('Cannelloni ricotta e spinaci', ('latticini',), (
        ('Cannelloni', 70),
        ('Ricotta', 120),
        ('Spinaci surgelati', 100),
        ('Besciamella', 40),
        ('Sugo al pomodoro', 60),
        ('Parmigiano grattugiato', 10),
        ('Noce moscata', None),
        ('Sale', None),
    )),
    ('Zuppa di legumi', ('legumi',), (
        ('Fagioli borlotti lessati', 70),
        ('Ceci lessati', 70),
        ('Lenticchie lessate', 70),
        ('Brodo vegetale', 250),
        ('Passata di pomodoro', 50),
        ('Carota', 30),
        ('Cipolla', 30),
        ('Sedano', 20),
        ('Pane integrale', 60),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Minestrone con formaggio', ('latticini',), (
        ('Minestrone surgelato', 350),
        ('Brodo vegetale', 250),
        ('Parmigiano grattugiato', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Vellutata di zucca con formaggio', ('latticini',), (
        ('Zucca', 350),
        ('Patate', 100),
        ('Cipolla', 30),
        ('Brodo vegetale', 250),
        ('Parmigiano grattugiato', 30),
        ('Pane integrale', 50),
        ('Olio EVO', None),
        ('Noce moscata', None),
        ('Sale', None),
    )),
    ('Minestrina con il formaggio', ('latticini',), (
        ('Tempestine', 60),
        ('Brodo vegetale', 350),
        ('Parmigiano grattugiato', 30),
    )),
    ('Minestra del prete', ('uova',), (
        ('Brodo di carne', 350),
        ('Uova', 2),
        ('Sale', None),
    )),
    ('Tortellini in brodo', ('carne rossa',), (
        ('Tortellini', 120),
        ('Brodo di carne', 350),
        ('Parmigiano grattugiato', 15),
    )),
    ('Pappa al pomodoro e formaggio', ('latticini',), (
        ('Pane raffermo', 100),
        ('Pomodori pelati', 200),
        ('Brodo vegetale', 200),
        ('Parmigiano grattugiato', 30),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Basilico', None),
    )),
    ('Pasta zafferano, speck e zucchine', ('carne rossa',), (
        ('Pasta', 80),
        ('Speck', 40),
        ('Zucchine', 150),
        ('Parmigiano grattugiato', 15),
        ('Zafferano', None),
        ('Olio EVO', None),
    )),
    ('Pasta al salmone', ('pesce',), (
        ('Pasta', 80),
        ('Salmone affumicato', 100),
        ('Panna da cucina', 30),
        ('Pepe', None),
    )),
    ('Pasta gamberetti zucchine e zafferano', ('pesce',), (
        ('Pasta', 80),
        ('Gamberetti surgelati', 200),
        ('Zucchine', 150),
        ('Zafferano', None),
        ('Olio EVO', None),
        ('Aglio', None),
    )),
    ('Pasta in bianco con il formaggio', ('latticini',), (
        ('Pasta', 80),
        ('Parmigiano grattugiato', 40),
        ('Burro', None),
    )),
    ('Pomodori ripieni di riso', ('latticini',), (
        ('Pomodori da riso', 300),
        ('Riso', 60),
        ('Patate', 100),
        ('Mozzarella', 80),
        ('Parmigiano grattugiato', 10),
        ('Olio EVO', None),
        ('Basilico', None),
        ('Aglio', None),
    )),
    ('Zuppa verza e fagioli (farinata) con formaggio', ('latticini',), (
        ('Verza', 200),
        ('Fagioli borlotti lessati', 120),
        ('Farina di mais', 50),
        ('Brodo vegetale', 350),
        ('Carota', 30),
        ('Cipolla', 30),
        ('Sedano', 20),
        ('Parmigiano grattugiato', 20),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Ravioli ricotta e spinaci al pomodoro', ('latticini',), (
        ('Ravioli ricotta e spinaci', 150),
        ('Sugo al pomodoro', 80),
        ('Parmigiano grattugiato', 10),
    )),
    ('Pasta pomodoro piselli e formaggio', ('latticini',), (
        ('Pasta', 80),
        ('Sugo al pomodoro', 80),
        ('Piselli surgelati', 80),
        ('Parmigiano grattugiato', 30),
        ('Olio EVO', None),
    )),
    ('Pasta pomodorini e stracchino', ('latticini',), (
        ('Pasta', 80),
        ('Pomodorini', 150),
        ('Stracchino', 80),
        ('Olio EVO', None),
        ('Basilico', None),
    )),
    ('Pasta crema di peperoni e ricotta', ('latticini',), (
        ('Pasta', 80),
        ('Peperoni', 200),
        ('Cipolla', 30),
        ('Ricotta', 150),
        ('Parmigiano grattugiato', 10),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Pasta crema di zucchine e burrata', ('latticini',), (
        ('Pasta', 80),
        ('Zucchine', 200),
        ('Burrata', 80),
        ('Olio EVO', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Gnocchi porro e gamberi', ('pesce',), (
        ('Gnocchi di patate', 180),
        ('Porro', 80),
        ('Gamberetti surgelati', 200),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Farro pomodoro mozzarella e olive', ('latticini',), (
        ('Farro', 80),
        ('Pomodorini', 150),
        ('Mozzarella', 100),
        ('Olive', 20),
        ('Olio EVO', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Piadina pomodoro mozzarella e crudo', ('carne rossa', 'latticini'), (
        ('Piadina', 1),
        ('Prosciutto crudo', 35),
        ('Mozzarella', 60),
        ('Pomodori', 100),
    )),
    ('Burrito di carne', ('carne rossa', 'carne bianca'), (
        ('Tortillas', 2),
        ('Macinato di manzo magro', 100),
        ('Fagioli rossi lessati', 50),
        ('Peperoni', 100),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Cumino', None),
        ('Paprika', None),
        ('Sale', None),
    )),
    ('Pizza margherita', ('latticini',), (
        ('Impasto per pizza', 125),
        ('Passata di pomodoro', 80),
        ('Mozzarella', 100),
        ('Olio EVO', None),
        ('Origano', None),
        ('Basilico', None),
    )),
    ('Panzanella con formaggio', ('latticini',), (
        ('Pane raffermo', 90),
        ('Pomodori', 150),
        ('Cetriolo', 80),
        ('Cipolla', 30),
        ('Mozzarella', 100),
        ('Olio EVO', None),
        ('Aceto', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Panzanella con tonno', ('pesce',), (
        ('Pane raffermo', 90),
        ('Pomodori', 150),
        ('Cetriolo', 80),
        ('Cipolla', 30),
        ('Tonno al naturale', 150),
        ('Olio EVO', None),
        ('Aceto', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Panzanella con carne', ('carne bianca',), (
        ('Pane raffermo', 90),
        ('Pomodori', 150),
        ('Cetriolo', 80),
        ('Cipolla', 30),
        ('Petto di pollo', 175),
        ('Olio EVO', None),
        ('Aceto', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Fajitas di pollo', ('carne bianca',), (
        ('Petto di pollo', 175),
        ('Tortillas', 2),
        ('Peperoni', 150),
        ('Cipolla', 50),
        ('Lime', 0.5),
        ('Olio EVO', None),
        ('Cumino', None),
        ('Paprika', None),
        ('Sale', None),
    )),
    ('Sushi', ('pesce',), (
        ('Sushi', 1),
        ('Salsa di soia', None),
    )),
    ('Insalata ceci tonno e olive', ('pesce', 'legumi'), (
        ('Ceci lessati', 120),
        ('Tonno al naturale', 80),
        ('Olive', 20),
        ('Pomodorini', 100),
        ('Cipolla', 20),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Torta salata ricotta e spinaci', ('latticini',), (
        ('Pasta sfoglia', 0.25),
        ('Ricotta', 100),
        ('Spinaci surgelati', 150),
        ('Uova', 0.5),
        ('Parmigiano grattugiato', 10),
        ('Noce moscata', None),
        ('Sale', None),
    )),
    ('Burrito di pollo bbq', ('carne bianca',), (
        ('Tortillas', 2),
        ('Petto di pollo', 175),
        ('Salsa barbecue', 20),
        ('Peperoni', 100),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Avocado toast', ('uova',), (
        ('Pane integrale', 80),
        ('Avocado', 0.5),
        ('Uova', 2),
        ('Sale', None),
        ('Pepe', None),
    )),
    ('Uova sode', ('uova',), (
        ('Uova', 2),
        ('Sale', None),
    )),
    ('Uova al tegamino', ('uova',), (
        ('Uova', 2),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Uova strapazzate', ('uova',), (
        ('Uova', 2),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Frittata uova e verdure', ('uova',), (
        ('Uova', 2),
        ('Zucchine', 100),
        ('Peperoni', 80),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Pollo alle mandorle', ('carne bianca',), (
        ('Petto di pollo', 120),
        ('Mandorle', 10),
        ('Cipolla', 30),
        ('Salsa di soia', None),
        ('Farina', None),
        ('Olio EVO', None),
    )),
    ('Pollo al limone', ('carne bianca',), (
        ('Petto di pollo', 175),
        ('Limone', 0.5),
        ('Farina', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Involtini di pollo feta e prosciutto', ('carne bianca',), (
        ('Petto di pollo', 100),
        ('Prosciutto crudo', 20),
        ('Feta', 12),
        ('Olio EVO', None),
        ('Salvia', None),
        ('Sale', None),
    )),
    ('Pollo ai ferri', ('carne bianca',), (
        ('Petto di pollo', 175),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Pollo alla salvia', ('carne bianca',), (
        ('Petto di pollo', 175),
        ('Salvia', None),
        ('Farina', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Rolle di pollo in forno', ('carne bianca',), (
        ('Petto di pollo', 115),
        ('Prosciutto cotto', 15),
        ('Scamorza', 10),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Pollo arrosto', ('carne bianca',), (
        ('Pollo intero', 250),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Aglio', None),
        ('Sale', None),
    )),
    ('Sovracosce di pollo arrosto', ('carne bianca',), (
        ('Sovracosce di pollo', 220),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Pollo e verdure alla soia', ('carne bianca',), (
        ('Petto di pollo', 175),
        ('Zucchine', 100),
        ('Peperoni', 80),
        ('Carota', 50),
        ('Cipolla', 30),
        ('Salsa di soia', None),
        ('Olio EVO', None),
    )),
    ('Spiedini di pollo e verdure', ('carne bianca',), (
        ('Petto di pollo', 175),
        ('Peperoni', 100),
        ('Zucchine', 100),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Pollo peperoni e cumino', ('carne bianca',), (
        ('Petto di pollo', 175),
        ('Peperoni', 200),
        ('Cipolla', 30),
        ('Cumino', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Hamburger di pollo', ('carne bianca',), (
        ('Hamburger di pollo', 120),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Salsiccia di pollo', ('carne bianca',), (
        ('Salsiccia di pollo', 100),
    )),
    ('Hamburger di manzo', ('carne rossa',), (
        ('Hamburger di manzo', 125),
        ('Sale', None),
    )),
    ('Panino con hamburger di manzo', ('carne rossa',), (
        ('Panino per hamburger', 1),
        ('Hamburger di manzo', 125),
        ('Pomodori', 50),
        ('Insalata', 20),
        ('Senape', None),
        ('Sale', None),
    )),
    ('Spezzatino di manzo', ('carne rossa',), (
        ('Manzo per spezzatino', 160),
        ('Passata di pomodoro', 80),
        ('Carota', 50),
        ('Cipolla', 50),
        ('Sedano', 20),
        ('Farina', None),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Roastbeef', ('carne rossa',), (
        ('Manzo per roastbeef', 160),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Polpettone', ('carne bianca', 'carne rossa', 'latticini', 'uova'), (
        ('Macinato di manzo magro', 90),
        ('Uova', 0.5),
        ('Parmigiano grattugiato', 10),
        ('Pane raffermo', 25),
        ('Latte', 20),
        ('Pangrattato', None),
        ('Prezzemolo', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Hummus di ceci', ('legumi',), (
        ('Ceci lessati', 140),
        ('Tahina', 10),
        ('Limone', 0.25),
        ('Carota', 100),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Cumino', None),
        ('Sale', None),
    )),
    ('Salsiccia di pollo e fagioli', ('legumi', 'carne bianca'), (
        ('Salsiccia di pollo', 60),
        ('Fagioli cannellini lessati', 90),
        ('Sugo al pomodoro', 60),
        ('Olio EVO', None),
        ('Salvia', None),
    )),
    ('Salmone in padella', ('pesce',), (
        ('Salmone fresco', 130),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Orata al forno', ('pesce',), (
        ('Orata', 1),
        ('Limone', 0.5),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
        ('Sale', None),
    )),
    ('Merluzzo impanato al forno', ('pesce',), (
        ('Merluzzo', 225),
        ('Limone', 0.25),
        ('Pangrattato', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Soute di cozze', ('pesce',), (
        ('Cozze', 500),
        ('Limone', 0.25),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
        ('Pepe', None),
    )),
    ('Totani e piselli', ('pesce',), (
        ('Totani', 225),
        ('Piselli surgelati', 100),
        ('Passata di pomodoro', 80),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Sale', None),
    )),
    ('Polpo e patate', ('pesce',), (
        ('Polpo', 250),
        ('Patate', 200),
        ('Limone', 0.25),
        ('Olio EVO', None),
        ('Prezzemolo', None),
        ('Sale', None),
    )),
    ('Tonno in padella', ('pesce',), (
        ('Tonno fresco', 200),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Polpette di pollo', ('carne bianca',), (
        ('Macinato di pollo', 110),
        ('Parmigiano grattugiato', 10),
        ('Pane raffermo', 20),
        ('Latte', 20),
        ('Pangrattato', None),
        ('Prezzemolo', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Polpette di manzo', ('carne rossa',), (
        ('Macinato di manzo magro', 110),
        ('Uova', 0.5),
        ('Parmigiano grattugiato', 10),
        ('Pane raffermo', 20),
        ('Latte', 20),
        ('Pangrattato', None),
        ('Prezzemolo', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Polpette di ricotta', ('latticini',), (
        ('Ricotta', 120),
        ('Parmigiano grattugiato', 10),
        ('Uova', 0.5),
        ('Pangrattato', None),
        ('Basilico', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Polpette di pesce', ('pesce',), (
        ('Merluzzo', 200),
        ('Patate', 80),
        ('Parmigiano grattugiato', 10),
        ('Uova', 0.5),
        ('Pangrattato', None),
        ('Prezzemolo', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Polpette di ceci', ('legumi',), (
        ('Ceci lessati', 150),
        ('Parmigiano grattugiato', 10),
        ('Cipolla', 20),
        ('Pangrattato', None),
        ('Prezzemolo', None),
        ('Cumino', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Pollo al curry', ('carne bianca',), (
        ('Petto di pollo', 150),
        ('Yogurt greco 0%', 50),
        ('Cipolla', 30),
        ('Curry', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Vitello tonnato', ('carne rossa',), (
        ('Girello di vitello', 140),
        ('Tonno al naturale', 30),
        ('Maionese light', 12),
        ('Acciughe', 3),
        ('Capperi', None),
        ('Sale', None),
    )),
    ('Calamari ripieni', ('pesce',), (
        ('Calamari', 200),
        ('Parmigiano grattugiato', 10),
        ('Pangrattato', None),
        ('Prezzemolo', None),
        ('Aglio', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Seppie e piselli', ('pesce',), (
        ('Seppie', 225),
        ('Piselli surgelati', 100),
        ('Passata di pomodoro', 80),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Polpette tonno e ricotta', ('pesce', 'latticini'), (
        ('Tonno al naturale', 100),
        ('Ricotta', 80),
        ('Parmigiano grattugiato', 10),
        ('Pangrattato', None),
        ('Prezzemolo', None),
        ('Olio EVO', None),
    )),
    ('Zucchine ripiene manzo', ('carne rossa',), (
        ('Zucchine', 250),
        ('Macinato di manzo magro', 120),
        ('Parmigiano grattugiato', 10),
        ('Pane raffermo', 15),
        ('Passata di pomodoro', 50),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Zucchine ripiene pollo', ('carne bianca',), (
        ('Zucchine', 250),
        ('Macinato di pollo', 120),
        ('Parmigiano grattugiato', 10),
        ('Pane raffermo', 15),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Polpette di patate', ('latticini',), (
        ('Patate', 250),
        ('Parmigiano grattugiato', 20),
        ('Scamorza', 40),
        ('Uova', 0.5),
        ('Pangrattato', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Frittata di patate', ('uova',), (
        ('Uova', 2),
        ('Patate', 150),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Frittata di zucchine', ('uova',), (
        ('Uova', 2),
        ('Zucchine', 200),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Salmone in forno', ('pesce',), (
        ('Salmone fresco', 130),
        ('Limone', 0.25),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Polpo alla luciana', ('pesce',), (
        ('Polpo', 250),
        ('Pomodori pelati', 150),
        ('Olive', 15),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Capperi', None),
        ('Peperoncino', None),
        ('Prezzemolo', None),
    )),
    ('Polpette di zucchine', ('latticini',), (
        ('Zucchine', 250),
        ('Parmigiano grattugiato', 25),
        ('Ricotta', 60),
        ('Uova', 0.5),
        ('Pangrattato', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Feta in forno', ('latticini',), (
        ('Feta', 100),
        ('Pomodorini', 150),
        ('Olive', 15),
        ('Olio EVO', None),
        ('Origano', None),
    )),
    ('Rotolo di frittata farcito', ('uova', 'latticini', 'carne rossa'), (
        ('Uova', 1.5),
        ('Prosciutto cotto', 25),
        ('Scamorza', 15),
        ('Spinaci surgelati', 80),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Melanzane alla pizzaiola', ('latticini',), (
        ('Melanzane', 250),
        ('Passata di pomodoro', 80),
        ('Mozzarella', 80),
        ('Parmigiano grattugiato', 10),
        ('Olio EVO', None),
        ('Origano', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Nugget di pollo in forno', ('carne bianca',), (
        ('Petto di pollo', 160),
        ('Corn flakes', 20),
        ('Uova', 0.25),
        ('Olio EVO', None),
        ('Paprika', None),
        ('Sale', None),
    )),
    ('Crepes di spinaci con philadelphia e salmone', ('pesce', 'latticini'), (
        ('Uova', 0.5),
        ('Latte', 60),
        ('Spinaci surgelati', 80),
        ('Philadelphia', 40),
        ('Salmone affumicato', 60),
        ('Farina', None),
        ('Burro', None),
        ('Sale', None),
    )),
    ('Trippa', ('carne rossa',), (
        ('Trippa', 200),
        ('Passata di pomodoro', 100),
        ('Carota', 30),
        ('Cipolla', 30),
        ('Sedano', 20),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Gamberoni', ('pesce',), (
        ('Gamberoni', 350),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
        ('Sale', None),
    )),
    ('Fettine di manzo', ('carne rossa',), (
        ('Fettine di manzo', 175),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Bollito', ('carne rossa', 'carne bianca'), (
        ('Manzo da bollito', 80),
        ('Sovracosce di pollo', 120),
        ('Carota', 50),
        ('Cipolla', 50),
        ('Sedano', 30),
        ('Sale', None),
    )),
    ('Petti di pollo alla senape', ('carne bianca',), (
        ('Petto di pollo', 175),
        ('Senape', None),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Insalata di seppie', ('pesce',), (
        ('Seppie', 225),
        ('Sedano', 30),
        ('Carota', 30),
        ('Limone', 0.5),
        ('Olio EVO', None),
        ('Prezzemolo', None),
        ('Sale', None),
    )),
    ('Caprese', ('latticini',), (
        ('Mozzarella', 100),
        ('Pomodori', 200),
        ('Olio EVO', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Tomino', ('latticini',), (
        ('Tomino', 1),
    )),
    ('Fiocchi di latte', ('latticini',), (
        ('Fiocchi di latte', 200),
    )),
    ('Zucchine lesse / vapore', (None,), (
        ('Zucchine', 250),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Cavolfiore lesso / vapore', (None,), (
        ('Cavolfiore', 250),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Broccoli lessi / vapore', (None,), (
        ('Broccoli', 250),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Spinaci', (None,), (
        ('Spinaci surgelati', 200),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Sale', None),
    )),
    ('Piselli', (None,), (
        ('Piselli surgelati', 150),
        ('Cipolla', 20),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Fagiolini', (None,), (
        ('Fagiolini surgelati', 200),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Pomodori', (None,), (
        ('Pomodori', 250),
        ('Olio EVO', None),
        ('Origano', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Purè di patate', (None,), (
        ('Patate', 250),
        ('Latte', 60),
        ('Burro', None),
        ('Noce moscata', None),
        ('Sale', None),
    )),
    ('Patate lesse / vapore', (None,), (
        ('Patate', 250),
        ('Olio EVO', None),
        ('Prezzemolo', None),
        ('Sale', None),
    )),
    ('Patate al forno', (None,), (
        ('Patate', 250),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Verdure al forno', (None,), (
        ('Zucchine', 100),
        ('Peperoni', 100),
        ('Melanzane', 100),
        ('Cipolla', 30),
        ('Olio EVO', None),
        ('Origano', None),
        ('Sale', None),
    )),
    ('Peperonata', (None,), (
        ('Peperoni', 250),
        ('Cipolla', 80),
        ('Passata di pomodoro', 75),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Sale', None),
    )),
    ('Zucchine al pomodoro', (None,), (
        ('Zucchine', 250),
        ('Passata di pomodoro', 80),
        ('Cipolla', 20),
        ('Olio EVO', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Zucchine in padella', (None,), (
        ('Zucchine', 250),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Sale', None),
    )),
    ('Zucchine alla soia', (None,), (
        ('Zucchine', 250),
        ('Salsa di soia', None),
        ('Olio EVO', None),
    )),
    ('Zucchine trifolate', (None,), (
        ('Zucchine', 250),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
        ('Sale', None),
    )),
    ('Insalata finocchi e arance', (None,), (
        ('Finocchi', 200),
        ('Arance', 0.5),
        ('Olio EVO', None),
        ('Sale', None),
        ('Pepe', None),
    )),
    ('Verdure gratinate', (None,), (
        ('Zucchine', 100),
        ('Melanzane', 100),
        ('Pomodori', 100),
        ('Parmigiano grattugiato', 5),
        ('Pangrattato', None),
        ('Olio EVO', None),
        ('Origano', None),
        ('Sale', None),
    )),
    ('Finocchi lessi / vapore', (None,), (
        ('Finocchi', 250),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Asparagi', (None,), (
        ('Asparagi', 250),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Verza in padella', (None,), (
        ('Verza', 250),
        ('Cipolla', 20),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Minestrone', (None,), (
        ('Minestrone surgelato', 300),
        ('Brodo vegetale', 250),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Carote lesse', (None,), (
        ('Carota', 200),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Carote in padella', (None,), (
        ('Carota', 200),
        ('Olio EVO', None),
        ('Prezzemolo', None),
        ('Sale', None),
    )),
    ('Carote fresche', (None,), (
        ('Carota', 150),
    )),
    ('Funghi', (None,), (
        ('Funghi surgelati', 250),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Prezzemolo', None),
        ('Sale', None),
    )),
    ('Cavolfiore in padella', (None,), (
        ('Cavolfiore', 250),
        ('Olio EVO', None),
        ('Aglio', None),
        ('Sale', None),
    )),
    ('Cavolfiore al forno', (None,), (
        ('Cavolfiore', 250),
        ('Olio EVO', None),
        ('Pangrattato', None),
        ('Paprika', None),
        ('Sale', None),
    )),
    ('Insalata', (None,), (
        ('Insalata', 80),
        ('Olio EVO', None),
        ('Aceto', None),
        ('Sale', None),
    )),
    ('Vellutata di porri con formaggio', ('latticini',), (
        ('Porro', 200),
        ('Patate', 250),
        ('Brodo vegetale', 300),
        ('Parmigiano grattugiato', 30),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Vellutata di patate con formaggio', ('latticini',), (
        ('Patate', 250),
        ('Cipolla', 50),
        ('Brodo vegetale', 300),
        ('Parmigiano grattugiato', 30),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Vellutata di zucchine con formaggio', ('latticini',), (
        ('Zucchine', 300),
        ('Patate', 150),
        ('Cipolla', 30),
        ('Brodo vegetale', 250),
        ('Parmigiano grattugiato', 30),
        ('Pane integrale', 40),
        ('Olio EVO', None),
        ('Basilico', None),
        ('Sale', None),
    )),
    ('Vellutata di zucca', (None,), (
        ('Zucca', 250),
        ('Patate', 50),
        ('Cipolla', 20),
        ('Brodo vegetale', 200),
        ('Olio EVO', None),
        ('Noce moscata', None),
        ('Sale', None),
    )),
    ('Vellutata di porri', (None,), (
        ('Porro', 150),
        ('Patate', 100),
        ('Brodo vegetale', 200),
        ('Olio EVO', None),
        ('Sale', None),
    )),
    ('Vellutata di patate', (None,), (
        ('Patate', 200),
        ('Cipolla', 30),
        ('Brodo vegetale', 200),
        ('Olio EVO', None),
        ('Rosmarino', None),
        ('Sale', None),
    )),
    ('Vellutata di zucchine', (None,), (
        ('Zucchine', 250),
        ('Patate', 50),
        ('Cipolla', 20),
        ('Brodo vegetale', 200),
        ('Olio EVO', None),
        ('Basilico', None),
        ('Sale', None),
    )),
]
