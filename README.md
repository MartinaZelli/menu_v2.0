# Gestione Menù v2

Applicazione web per la generazione automatica e il salvataggio di menù
settimanali, con vincoli su proteine, stagionalità e tempo di preparazione.

**Stack:** due applicazioni, due immagini. Backend FastAPI + SQLAlchemy +
MySQL/MariaDB (`ghcr.io/martinazelli/menu`); frontend HTML/JS vanilla servito da
nginx (`ghcr.io/martinazelli/menu-frontend`). Nessun build step per il frontend.

---

## Struttura

```text
.
├── docker-compose.yml           # sviluppo locale: backend, frontend, proxy
├── .env                         # NON versionato: credenziali DB + HOST_IP
├── deploy/
│   ├── chart/                   # chart Helm per il cluster homelab (bjw-s common)
│   └── compose/proxy.conf       # proxy di sviluppo: stessa divisione dell'Ingress
├── .trivyignore                 # falle accettate dalla scansione, con motivo e scadenza
├── .github/dependabot.yml       # proposte settimanali di aggiornamento
├── .github/workflows/           # ci.yml: controlli su ogni PR; publish.yml: due immagini + chart a
│                                # ogni release; controlli.yml: i controlli, richiamati da entrambi;
│                                # scansione.yml: falle note nelle due immagini
├── .claude/rules/               # regole per Claude Code (vedi CLAUDE.md)
├── backend/
│   ├── Dockerfile
│   ├── main.py                  # entrypoint: registra router e documentazione, avvia uvicorn
│   ├── requirements.txt
│   ├── requirements-dev.txt     # dipendenze di test (NON entrano nell'immagine)
│   ├── pytest.ini
│   ├── ruff.toml                # configurazione del linter
│   ├── verifica_immagine.sh     # migrazioni e API dell'immagine su un MySQL vero (anche in CI)
│   ├── popola_db.py             # script di inizializzazione/sincronizzazione DB
│   ├── data_piatti.py           # dataset dei piatti (usato da popola_db.py)
│   ├── bozze_ricette/           # foglio di lavoro delle ricette (non entra nell'immagine)
│   ├── src/
│   │   ├── __init__.py
│   │   ├── attesa_db.py         # attesa del database, condivisa popola_db/migrazioni
│   │   ├── config.py            # configurazione del DB, condivisa app/popola_db
│   │   ├── costanti.py          # GIORNI, MOMENTI, ID_SEGNAPOSTO, PERSONE_DEFAULT
│   │   ├── documentazione.py    # riferimento Scalar delle API su /docs/scalar
│   │   ├── migrazioni.py        # python3 -m src.migrazioni: applica le migrazioni Alembic
│   │   ├── migrations/          # ambiente Alembic e revisioni (schema + dati iniziali)
│   │   ├── database.py          # modelli ORM SQLAlchemy + get_db() + init_db()
│   │   ├── enums.py             # Proteina, Stagione, Tipologia, Ruolo, Giorni_settimana
│   │   ├── health.py            # sonde /health/live e /health/ready
│   │   ├── ingredienti.py       # RigaIngrediente, Ricetta, ListaSpesa (Pydantic)
│   │   ├── lista_spesa.py       # componi_lista() (pura), salvataggio e lettura della lista
│   │   ├── piatto.py            # Piatto, PiattoNelMenu (+ ruolo), PiattoCreate
│   │   ├── piatto_manuale.py    # modello Pydantic PiattoManuale (pasto bloccato)
│   │   ├── richiesta_menu.py    # modello Pydantic Richiesta (body di POST /menu)
│   │   ├── ricette.py           # catalogo degli ingredienti, ricette di piatti e pasti
│   │   ├── risposta_menu.py     # modelli Pydantic Pasti / Pasti_settimana / Risposta
│   │   ├── router.py            # endpoint FastAPI
│   │   └── service.py           # generazione, contorni, storico, piatti
│   └── tests/                   # pytest su SQLite in memoria
└── frontend/
    ├── Dockerfile               # nginx non privilegiato, porta 8080
    ├── nginx.conf               # Cache-Control: no-cache, nessun fallback su index.html
    ├── verifica_immagine.sh     # smoke test dell'immagine (anche in CI)
    └── static/
        ├── comune.js            # codice condiviso: escape, date, schede, editor ingredienti, lista
        ├── comune.css           # stile condiviso, compresa la vista smartphone
        ├── index.html           # generatore di menù
        ├── piatti.html          # gestione anagrafica piatti, con le ricette
        ├── ingredienti.html     # catalogo degli ingredienti: correggere, unire, eliminare
        └── storico.html         # menù salvati
```

⚠️ `popola_db.py` e `data_piatti.py` stanno nella radice di `backend/`, non in
`src/`. Nel container vengono copiati in `/app/popola_db/`.

---

## Architettura

### Due immagini, tre processi

| Processo | Immagine | Comando | Ruolo |
|---|---|---|---|
| API | `menu` | `python3 main.py` (default del Dockerfile) | serve le API su :8000 |
| inizializzazione | `menu` | `python3 popola_db/popola_db.py` oppure `python3 -m src.migrazioni` | crea le tabelle e i dati, poi termina |
| pagine | `menu-frontend` | nginx (default dell'immagine) | serve le pagine su :8080 |

Il popolamento usa la stessa immagine delle API: un'immagine è un **ambiente
di esecuzione**, e il comando si sceglie all'avvio. Le pagine invece hanno
un'immagine propria: non condividono nulla con Python, e così si rilasciano e
si mettono in cache indipendentemente dalle API.

`popola_db.py` **non** viene eseguito dall'applicazione all'avvio: è un processo a
sé, che va lanciato prima o indipendentemente.

### Instradamento per percorso

Il frontend chiama le API con percorsi relativi (`/menu/...`), quindi le due
applicazioni stanno dietro lo stesso host e la divisione è per percorso:

| Percorso | Destinazione |
|---|---|
| `/menu`, `/menu/...` | backend :8000 |
| `/docs`, `/docs/...` (Swagger, Scalar) | backend :8000 |
| `/openapi.json` | backend :8000 |
| tutto il resto | frontend :8080 |

Le pagine chiamano le API con `chiamaServer()` (`comune.js`): se la sessione del
proxy di login è finita ricaricano la pagina, passano dal login e ritrovano ciò
che non era salvato ([frontend/CLAUDE.md](frontend/CLAUDE.md)). Perché funzioni,
il proxy di login deve rispondere 401, e non con il redirect, sui percorsi delle
API (oauth2-proxy: `api-route: ^/menu(/|$)`; le pagine statiche non stanno sotto
`/menu`) e servire `/oauth2/auth` sullo stesso host.

`/health` non è instradato: le sonde servono all'orchestratore, non al
pubblico. La regola è scritta in tre posti da tenere allineati: l'Ingress del
chart (`deploy/chart/values.yaml`), il proxy di sviluppo
(`deploy/compose/proxy.conf`) e HAProxy nel laboratorio Ansible (proposta nella
issue [iac-homelab-opentofu-ansible#1](https://github.com/MartinaZelli/iac-homelab-opentofu-ansible/issues/1)).

nginx aggiunge `Cache-Control: no-cache` a ogni pagina
([frontend/nginx.conf](frontend/nginx.conf)). Senza, il browser applica la
freschezza euristica e dopo un rilascio continua a mostrare per giorni le
pagine vecchie. `no-cache` non vieta la cache: obbliga a riconvalidare con
l'ETag, e se il file non è cambiato il server risponde `304` senza corpo.

### Due livelli di modelli, allineati a mano

- **ORM SQLAlchemy** in `src/database.py`: `PiattoDB`, `MacroDB`, `SettimanaDB`,
  `PastoSalvatoDB`.
- **Pydantic** in `src/piatto.py` (`PiattoBase` → `Piatto`, che aggiunge l'`id`,
  e `PiattoCreate`, che non lo prevede perché lo assegna il database),
  `src/richiesta_menu.py`, `src/risposta_menu.py`.

La conversione da riga di database a modello Pydantic avviene con
`Piatto.model_validate(piatto_db)`, resa possibile da
`model_config = {"from_attributes": True}`.

Non esiste generazione automatica di un livello dall'altro: aggiungere una colonna
richiede di toccare entrambi i file.

⚠️ **Aggiungere una colonna a un modello ORM è la modifica più pericolosa del
repo.** `Base.metadata.create_all()` crea le tabelle mancanti ma **non esegue
`ALTER TABLE`**, e i due laboratori hanno volumi persistenti: la colonna non
comparirebbe e ogni query fallirebbe con `Unknown column`. L'applicazione
partirebbe comunque, perché l'engine è lazy, e HAProxy resterebbe verde perché
controlla un file statico. Serve una migrazione esplicita.

### Sessioni del database: chi apre chiude

Gli endpoint ricevono la sessione con `Depends(get_db)` e i service la ricevono
come parametro. Né gli uni né gli altri devono chiamare `db.close()`: la
chiusura avviene in un punto solo, nel `finally` di `get_db()`.

È anche ciò che rende testabile il codice: nei test
`app.dependency_overrides[get_db]` sostituisce la funzione con una che restituisce
una sessione SQLite, senza toccare né l'engine né i moduli.

### Gli enum non arrivano al database

`src/enums.py` definisce `Proteina`, `Stagione`, `Tipologia` e `Giorni_settimana`,
ma le colonne corrispondenti sono `String`, non `Enum` SQL. Sia `data_piatti.py`
sia `src/service.py` lavorano sui **valori stringa**:

```python
p.proteina == "carne bianca"     # confronto su stringa, non su Proteina.CARNE_BIANCA
```

`valore_enum()` in `src/enums.py` è l'unico punto che estrae `.value`.

Conseguenza: cambiare un `value` in `enums.py` non produce un errore di importazione,
ma rompe silenziosamente il matching finché i record già in tabella non vengono
riscritti.

### Doppia convenzione sui giorni

`Giorni_settimana` usa gli accenti (`"lunedì"`), mentre le chiavi interne dei pasti
e i campi di `Pasti_settimana` sono senza (`lunedi`). `service.py` normalizza con
`.replace("ì", "i")`. Qualunque codice che tocchi i giorni deve rispettare entrambe
le forme.

---

## Logica di generazione del menù

`genera_menu_ordinato()` in `src/service.py` riempie **14 slot** (7 giorni × pranzo
e cena). La settimana parte dal giorno di `data_inizio_settimana`, non per forza
di lunedì: `giorni_dal()` ruota l'ordine dei giorni, e tutti i passaggi seguono
l'ordine reale (conta per gli avanzi, che si cucinano il giorno prima). Prima le
**pietanze**, in cinque passaggi:

1. **Lettura dei vincoli** — legge dalla tabella `macro` le frequenze settimanali
   desiderate per ogni proteina.
2. **Binding dei pasti bloccati** — i `pasti_bloccati` scelti manualmente
   dall'utente vengono inseriti subito nella mappa dei pasti, e le loro proteine
   sottratte dalle frequenze residue.
3. **Costruzione del pool** — `genera_pool_proteine_dinamico()` produce una lista di
   proteine lunga quanto i posti liberi, ripetendo ciascuna secondo la sua frequenza
   e completando a caso, se non basta, fra le proteine con frequenza maggiore di
   zero. La lista viene mescolata.
4. **Pranzi lavorativi, a ritroso** — cicla sui giorni lavorativi dall'ultimo al
   primo, nell'ordine della settimana, e per ogni pranzo ancora vuoto sceglie una
   proteina dal pool, **fra quelle che hanno un piatto adatto a quel pasto**, poi
   un piatto che soddisfi tutti i filtri: proteina, stagione,
   `tempo <= tempo_massimo` e `adatto_al_lavoro == True`. I contorni sono esclusi
   dalle pietanze.
   Con probabilità **0.60** lo stesso piatto viene ripetuto nel giorno precedente
   (prima si tenta il pranzo, altrimenti la cena): è la logica degli avanzi, e il
   verso all'indietro serve proprio perché l'avanzo si cucina *prima* di essere
   consumato.
5. **Riempimento degli slot restanti** — stessa selezione, ma `adatto_al_lavoro` è
   richiesto solo se lo slot è un pranzo in un giorno lavorativo.

**Varietà.** `SceltaPietanze` ricorda i nomi già nel menù, compresi i pasti
bloccati, e preferisce i piatti nuovi. **La frequenza prevale sulla varietà**:
oltre agli avanzi, un piatto si ripete quando le proteine ancora previste non
hanno più piatti nuovi adatti, anche se ne avrebbe una proteina che ha già
raggiunto la sua frequenza. Succede soprattutto con un tempo massimo basso. Se
nessuna proteina del pool ha un piatto per quel pasto si usa un'altra proteina
con frequenza maggiore di zero; il segnaposto resta solo quando non ne ha nessuna.

**Stagioni.** Passano i piatti delle stagioni selezionate; `generico` è una
stagione come le altre, proposta di default dal frontend ma che si può togliere.
Un piatto con stagione NULL conta come `generico`.

### Contorni

Dopo le pietanze, un secondo passaggio aggiunge i contorni:

- li ricevono i **primi** e i **secondi**; il **piatto unico** no, e nemmeno i
  segnaposto e i pasti scritti a mano (l'utente può aggiungerne uno);
- non lo ricevono nemmeno i piatti con `vuole_contorno` a `false` (assente =
  sì). Per i pasti bloccati d'archivio vale il valore del database, non quello
  inviato dal client; un contorno bloccato dall'utente resta comunque;
- `abbina_contorni()` (funzione pura, testata a parte) raggruppa gli slot **a
  coppie**, perché un contorno si prepara una volta e si mangia due: prima le
  coppie degli avanzi (il contorno segue la pietanza ripetuta), poi ogni slot
  cerca un compagno vicino — lo slot dopo (pranzo + cena, o cena + pranzo del
  giorno dopo), altrimenti due slot dopo (pranzo + pranzo, cena + cena). Mai più
  di due slot per gruppo;
- `scegli_contorni()` assegna a ogni gruppo un contorno diverso finché ce ne
  sono, evitando finché possibile quelli bloccati. I contorni **ignorano la
  stagione** (nel dataset sono tutti `generico`) e il **tempo massimo vale per il contorno da solo**;
- pietanza e contorno si bloccano separatamente (`PiattoManuale.ruolo`), e
  `Richiesta.senza_contorno` elenca i pasti in cui l'utente ha scelto "nessun
  contorno".

Nella risposta ogni pasto è una lista di `PiattoNelMenu` (un `Piatto` più
`ruolo: pietanza | contorno`): prima la pietanza, poi l'eventuale contorno.

### Il piatto sentinella `id=999`

Se al punto 5 nessun piatto in anagrafica soddisfa i filtri, con nessuna proteina a
frequenza maggiore di zero, lo slot riceve un segnaposto:

```python
Piatto(id=999, nome=f"Manca {prot_scelta}", tempo=0, adatto_al_lavoro=False)
```

Non è un piatto reale. `salva_menu_settimanale()` lo riconosce e lo persiste come
`nome_manuale` + `proteina_manuale` con `piatto_id = None`. Lo stesso id hanno i
pasti scritti a mano e i "Manca contorno". Qualunque nuovo codice che manipoli i piatti
deve gestire questo valore magico — non c'è nulla, oltre all'id, che lo distingua.

### Salvataggio

`POST /menu/salva` fa un **upsert per `data_inizio`**: se esiste già una settimana
con quella data, i suoi `pasti_salvati` vengono **cancellati e riscritti**. Salvare
due volte la stessa settimana non duplica i record, ma sovrascrive il contenuto
precedente (il frontend chiede conferma se la data appartiene a un altro menù).
Ogni riga salva anche il `ruolo` (pietanza o contorno).

Insieme al menù si salvano le **persone** (della settimana e dei singoli pasti
diversi) e le ricette dei pasti scritti a mano, e si **rigenera la lista della
spesa** della settimana: tutto nello stesso commit, quindi menù e lista non
possono divergere.

### Modifica ed eliminazione dei piatti: il "distacco"

Un menù salvato è un documento storico: deve mostrare i piatti com'erano.
Prima di modificare o eliminare un piatto, `_stacca_dai_menu_salvati()` trasforma
i pasti che lo usano in copie fuori archivio (`piatto_id = NULL`, nome e
proteina copiati in `nome_manuale` e `proteina_manuale`) e copia la sua
**ricetta** in `pasto_ingredienti`. Per questo eliminare un piatto usato in un
menù **non dà più 409**: la foreign key non scatta, perché nessuna riga lo
referenzia più. Cambiare **solo** la ricetta non stacca nulla: di solito è una
correzione.

## Ingredienti e lista della spesa

Ogni piatto può avere una **ricetta**: righe ingrediente + quantità **per una
persona**. Gli ingredienti stanno in un **catalogo unico** (`ingredienti`), con
una sola unità ciascuno (`g`, `ml` o `pz`) e un flag **dispensa** (sale, olio,
spezie). L'unità unica è ciò che permette di sommare: un ingrediente già in
catalogo scritto con un'altra unità dà **409**.

La lista si calcola in `componi_lista()` (`src/lista_spesa.py`), una funzione
pura:

1. ogni piatto di ogni pasto conta per le **persone di quel pasto** (quelle
   della settimana, o l'eccezione del singolo pasto; 0 = nessuno, il pasto non
   entra);
2. le quantità si sommano per **(nome normalizzato, unità)**: "Pasta" compare
   una volta sola con il totale; lo stesso nome con due unità resta in due righe;
3. gli ingredienti di dispensa compaiono una volta, **senza quantità**;
4. i piatti **senza ricetta** (pasti scritti a mano senza ingredienti,
   segnaposto "Manca …", piatti d'archivio non ancora compilati) diventano
   **voci uniche** con le porzioni sommate.

Gli avanzi non hanno casi speciali: un piatto in due pasti conta le porzioni di
entrambi.

La lista è **salvata** (`liste_spesa` + `voci_lista_spesa`) ed è una
**fotografia**: nomi e numeri copiati, nessun riferimento ai piatti. Correggere
una ricetta dopo non la cambia; risalvare il menù la rigenera. Le settimane
salvate prima della 1.2.0 non ne hanno una: la si crea con
`POST /menu/settimane/{data}/lista-spesa` (lo storico lo fa al primo clic) e le
loro persone valgono `PERSONE_DEFAULT` (2).

Un pasto scritto a mano può avere la sua ricetta (salvata con il menù in
`pasto_ingredienti`) e, con una spunta, diventare un piatto dell'archivio.

Gli ingredienti nascono scrivendo le ricette. La pagina `ingredienti.html` serve
a sistemarli: rinominare, correggere unità e dispensa, **unire** due doppioni
(es. "pomodoro" e "pomodori": le ricette passano a quello che resta e, se una li
aveva entrambi, le quantità si sommano) ed eliminare quelli non usati.

---

## API

Tutti gli endpoint sono sotto il prefisso `/menu`.

| Metodo | Percorso | Descrizione |
|---|---|---|
| `POST` | `/menu` | genera un menù dai vincoli passati nel body (`Richiesta`) |
| `POST` | `/menu/salva` | salva il menù (con persone e ricette dei pasti a mano) e rigenera la sua lista della spesa; upsert per data, 409 se una ricetta non si accorda con il catalogo o se un piatto non è più in archivio |
| `GET` | `/menu/settimane` | menù salvati, dal più recente, con il numero di pasti |
| `GET` | `/menu/settimane/{data}` | un menù salvato, nella stessa forma di `POST /menu` (404 se non c'è) |
| `DELETE` | `/menu/settimane/{data}` | elimina un menù salvato e la sua lista (404 se non c'è) |
| `GET` | `/menu/settimane/{data}/lista-spesa` | la lista salvata, senza ricalcoli (404 se non c'è) |
| `POST` | `/menu/settimane/{data}/lista-spesa` | crea (o ricrea) la lista dal menù salvato (404 se il menù non c'è) |
| `GET` | `/menu/ingredienti` | catalogo degli ingredienti, con quante ricette di piatti e pasti salvati li usano |
| `PUT` | `/menu/ingredienti/{id}` | rinomina o corregge unità e dispensa (409 se il nome è di un altro ingrediente, o se si toglie dispensa e qualche ricetta non ha la quantità) |
| `POST` | `/menu/ingredienti/{id}/unisci/{destinazione}` | sposta le ricette su `destinazione` (sommando i doppioni) ed elimina l'ingrediente; 409 se le unità sono diverse o se una ricetta resterebbe senza quantità |
| `DELETE` | `/menu/ingredienti/{id}` | elimina un ingrediente non usato (409 se usato) |
| `GET` | `/menu/ricette` | ricette di tutti i piatti, `{id: [righe]}` |
| `GET` | `/menu/elenco-piatti` | elenco completo dei piatti, con `vuole_contorno` (`null` = sì) |
| `POST` | `/menu/aggiungi-piatto` | inserisce un piatto in anagrafica (`vuole_contorno` facoltativo) |
| `POST` | `/menu/aggiungi-piatti` | inserisce da 1 a 100 piatti (con ricetta facoltativa) in una transazione e restituisce gli `ids`: 422 per riga non valida, 409 con gli indici dei duplicati `(nome, proteina)` o degli ingredienti in conflitto |
| `PUT` | `/menu/modifica-piatto/{id}` | modifica un piatto e, se c'è il campo `ingredienti`, la sua ricetta; i menù salvati tengono la versione precedente (404, 409). Senza `vuole_contorno` (o con `null`) la scelta resta com'è; cambiare solo quella non stacca il piatto dai menù salvati |
| `DELETE` | `/menu/elimina-piatto/{id}` | rimuove un piatto, staccandolo dai menù salvati (404 se non esiste) |

Fuori dal prefisso, per le sonde di Kubernetes:

| Metodo | Percorso | Descrizione |
|---|---|---|
| `GET` | `/health/live` | il processo risponde. **Non tocca il database** |
| `GET` | `/health/ready` | il processo *e* il database rispondono (`SELECT 1`). 503 se no |

Documentazione delle API, per chi le usa da un'altra applicazione:

| Percorso | Contenuto |
|---|---|
| `/docs` | Swagger UI generata da FastAPI |
| `/docs/scalar` | riferimento [Scalar](https://scalar.com) con console di prova; il JavaScript arriva da jsDelivr a una versione fissata, telemetria e assistente AI spenti |
| `/openapi.json` | lo schema OpenAPI, per generare client |

ReDoc è spento: `/redoc` non sarebbe instradato. L'API **non ha
autenticazione**: un'altra applicazione la chiama direttamente (nel cluster dal
Service `menu:8000`, se una NetworkPolicy lo ammette; da fuori attraverso
l'Ingress su `/menu/...`).

**CORS non è abilitato**: le pagine stanno sulla stessa origine delle API e non
ne hanno bisogno. Il JavaScript di un altro sito non può leggere le risposte né
inviare JSON; `curl` e le chiamate da server a server non sono toccati, perché
CORS lo applica solo il browser. Non sostituisce l'autenticazione: una `POST`
senza corpo (es. unire due ingredienti, che ne elimina uno) il browser la invia
comunque, nasconde solo la risposta. Se servisse una pagina su un'altra origine, si
aggiunge `CORSMiddleware` in `backend/main.py` con l'elenco preciso delle
origini, mai `"*"`.

Le pagine le serve l'immagine del frontend: `http://host:porta/` serve
`index.html`, `/piatti.html` la pagina di anagrafica e
`/storico.html` i menù salvati, `/ingredienti.html` il catalogo degli ingredienti. `index.html?settimana=AAAA-MM-GG` apre un menù
salvato nel generatore; con `&data=AAAA-MM-GG` lo sposta su un'altra data
(per posizione: il primo giorno del menù diventa il giorno scelto) e salvandolo
se ne crea una copia. Sotto i 700px di larghezza le pagine passano alla vista
smartphone (settimana con i giorni sulle righe, tabelle a schede).

Nei menù salvati un clic su un piatto apre i suoi ingredienti per quel pasto
(ricetta per persona × persone a tavola) e, se il piatto torna in altri pasti
della settimana (avanzi), il totale da cucinare in una volta. Nel generatore
le schede si scambiano trascinandole con il mouse (pietanza su pietanza,
contorno su contorno; non sugli schermi touch). Scambiando due pietanze di cui
una sola vuole il contorno, quello generato la segue. Scegliendo per un pasto
un piatto che non lo vuole, il contorno sparisce, salvo che sia bloccato; torna
se poi, senza aver tolto il blocco, si sceglie un piatto che lo vuole, o se
togliendo il blocco torna sotto un piatto che lo vuole (non dopo uno scambio o
una rigenerazione, né se ne è arrivato un altro). Togliendo il blocco torna il
piatto generato o salvato che stava sotto; se non ce n'è uno, quello scelto
resta nella cella, e dall'editor «Togli dal menù» la svuota. Le date si scrivono
gg/mm/aaaa in qualunque lingua del browser; tutte le finestre hanno la X in alto,
che resta visibile mentre il contenuto scorre.

**Perché le sonde sono due.** Kubernetes reagisce in modo opposto: se fallisce la
*liveness* **uccide e riavvia** il container, se fallisce la *readiness* lo toglie
dagli endpoint del Service lasciandolo vivo. Mettere il controllo del database
nella liveness farebbe riavviare in ciclo tutte le repliche a ogni singhiozzo del
database — si aggiunge carico a un database già in sofferenza, e riavviare l'app
non ripara il database. Nella readiness i pod restano vivi, smettono di ricevere
traffico e vi rientrano da soli.

Entrambe sono dichiarate `def` e non `async def`: un `SELECT 1` bloccante dentro
una funzione async bloccherebbe l'event loop per tutta la durata del timeout, e
in quella finestra **anche `/health/live` smetterebbe di rispondere**.

⚠️ I due laboratori non le usano ancora: HAProxy controlla `/piatti.html` e i
manifest Kubernetes non hanno probe. Vanno configurate a mano — vedi `NOTE_LAB.md`.

---

## Configurazione

Tutta via variabili d'ambiente, con default pensati per lo sviluppo locale:

| Variabile | Default | Note |
|---|---|---|
| `DB_HOST` | `db` | nome del servizio nella rete Docker/Kubernetes |
| `DB_PORT` | `3306` | |
| `DB_NAME` | `menu_progetto` | **nel deploy Kubernetes è `menu`** |
| `DB_USER` | `menu` | |
| `DB_PASSWORD` | `menu` | |
| `HOST_IP` | *(nessuno)* | usato **solo** da Compose per il binding della porta |

Facoltative, tutte con un default che riproduce il comportamento precedente:

| Variabile | Default | Note |
|---|---|---|
| `DB_STRICT` | `false` | se `true`, l'uso di un default termina il processo con codice 1 |
| `DB_RETRY_TENTATIVI` | `30` | tentativi di connessione di `popola_db.py` |
| `DB_RETRY_ATTESA` | `5` | secondi fra un tentativo e l'altro |
| `POPOLA_DB_SVUOTA_STORICO` | `true` | se `false`, il popolamento non azzera `pasti_salvati` |
| `POPOLA_DB_ABILITATO` | `true` | se `false`, `popola_db.py` esce con 0 senza collegarsi al database |

I default esistono per retrocompatibilità locale: **in qualsiasi deploy vanno
sovrascritti tutti**, `DB_NAME` incluso.

`DB_*` sono lette in **un solo punto**, `src/config.py`, importato sia dall'app
sia da `popola_db.py`. Il modulo sta in `src/` e non nella radice perché il
Dockerfile elenca i file uno per uno: un modulo nella radice supererebbe il build
e fallirebbe all'avvio con `ModuleNotFoundError`.

### Diagnostica all'avvio

L'applicazione e `popola_db.py` stampano, come prima cosa, a quale database si
stanno collegando e **se un valore proviene da un default**:

```
[config] DB_HOST=mysql.db.svc.cluster.local  (da ambiente)
[config] DB_NAME=menu_progetto  (DEFAULT — nessuna variabile d'ambiente!)
[config] DSN: mysql+pymysql://menu_user:***@mysql.db.svc.cluster.local:3306/menu
```

La password è sempre mascherata. Serve perché i default sono sbagliati **in modo
plausibile**: producono un errore di connessione o, peggio, una connessione a un
database esistente ma diverso da quello atteso. Senza questa riga il fallback
resta invisibile finché non si indaga.

Con `DB_STRICT=true` un fallback diventa un errore fatale. Il controllo è
eseguito da `main()` e da `popola_db()`, **mai a livello di modulo**: un
`sys.exit` all'import farebbe fallire `import src.database`, mandando il
container in crashloop e impedendo perfino l'esecuzione dei test.

`popola_db.py` richiede inoltre `PYTHONPATH=/app` nel container, perché gira da
`/app/popola_db/` ma importa `from src.database import ...`.

### Il file `.env` ha due ruoli distinti

Questo è il punto che più spesso confonde, e vale la pena chiarirlo:

1. **Interpolazione nel compose file.** Compose legge automaticamente `.env` dalla
   directory del progetto per risolvere i `${...}` scritti *dentro*
   `docker-compose.yml`. È così che viene valorizzato `HOST_IP` in
   `ports: - "${HOST_IP}:8000:80"` del proxy. Questa sostituzione avviene sulla
   macchina host, prima che il container esista.
2. **Variabili d'ambiente del container.** La direttiva `env_file: - .env` prende
   lo stesso file e ne inietta il contenuto *dentro* il container. È così che
   l'applicazione riceve `DB_HOST`, `DB_USER`, ecc.

Se `HOST_IP` manca, Compose non fallisce: emette un warning e lo sostituisce con
stringa vuota, ottenendo `":8000:80"`, che Docker interpreta come binding su
**tutte** le interfacce. Funziona, ma espone la porta oltre l'intenzione: se volevi
`127.0.0.1` ti ritrovi raggiungibile dalla rete locale.

```
WARN[0000] The "HOST_IP" variable is not set. Defaulting to a blank string.
```

---

## Schema del database

Nove tabelle, create da `Base.metadata.create_all()` dentro `popola_db.py`
oppure dalle migrazioni Alembic:

| Tabella | Contenuto |
|---|---|
| `piatti` | anagrafica dei piatti (173 record dal dataset); `vuole_contorno` dice se il piatto riceve un contorno |
| `macro` | frequenze settimanali desiderate per proteina (6 record) |
| `settimane` | una riga per settimana salvata, chiave `data_inizio` (unique) |
| `pasti_salvati` | i singoli piatti dei pasti, con FK verso `settimane` e `piatti`; `ruolo` (pietanza/contorno), `persone` se diverse dalla settimana e, per i pasti fuori archivio, `nome_manuale` e `proteina_manuale` |
| `ingredienti` | catalogo: nome (unique), unità (`g`/`ml`/`pz`), dispensa |
| `piatto_ingredienti` | ricette dei piatti d'archivio (quantità per una persona) |
| `pasto_ingredienti` | ricette dei pasti salvati fuori archivio |
| `liste_spesa` / `voci_lista_spesa` | la lista salvata di una settimana (una per settimana) |

`settimane` ha anche `persone` (NULL = settimana salvata prima della 1.2.0).

`piatti.vuole_contorno` è facoltativa: NULL vuol dire "nessuno ha scelto" e vale
sì. La aggiunge la migrazione `0007`, che mette "no" ai 47 piatti del dataset che
hanno già le verdure, solo dove il valore è ancora NULL. In `data_piatti.py` il
campo c'è solo su quei 47 e `popola_db.py`, che allinea tutto al dataset, riporta
anche questa scelta al valore di partenza.

Le foreign key verso piatto, pasto e lista hanno **ON DELETE CASCADE**:
`popola_db.py` cancella piatti e pasti salvati senza conoscere le ricette, e
senza CASCADE quelle DELETE fallirebbero.

Le frequenze in `macro`, definite in `popola_db.py`, sommano a 18 su 14 slot
settimanali: il pool viene troncato ai posti disponibili, quindi non tutte le
frequenze sono soddisfatte a ogni generazione.

---

## Esecuzione locale (Docker Compose)

`docker-compose.yml` serve allo **sviluppo locale**: i deploy usano le immagini
pubblicate. Definisce quattro servizi:

| Servizio | Cosa |
|---|---|
| `app` | backend, costruito da `backend/`; non pubblica porte |
| `popola-db` | stessa immagine, lancia `popola_db.py` e termina |
| `frontend` | pagine, costruito da `frontend/`; non pubblica porte |
| `proxy` | nginx su `${HOST_IP}:8000`, divide i percorsi come l'Ingress ([deploy/compose/proxy.conf](deploy/compose/proxy.conf)) |

> **Attenzione:** **non contiene un servizio MySQL.** Il default `DB_HOST=db` presuppone un database
> **già esistente e raggiungibile** su quella rete. Con il solo `docker compose up`
> l'applicazione parte ma non riesce a connettersi, e `popola-db` esaurisce i suoi
> 10 tentativi e termina con codice 1.

Serve un file `.env` nella radice — nota `HOST_IP`, che l'esempio precedente di
questo README ometteva:

```dotenv
HOST_IP=127.0.0.1
DB_HOST=db
DB_PORT=3306
DB_NAME=menu_progetto
DB_USER=menu
DB_PASSWORD=…
```

Poi, avendo un MySQL/MariaDB raggiungibile come `db` sulla rete `menu-network`:

```bash
docker compose up --build            # avvia backend, frontend e proxy
docker compose run --rm popola-db    # popola il database (processo separato)
```

Pagine e API rispondono su `http://127.0.0.1:8000` attraverso il proxy.

### Esecuzione senza container

```bash
cd backend
pip install -r requirements.txt
python3 main.py                      # API su 0.0.0.0:8000 (senza pagine)
PYTHONPATH=. python3 popola_db.py    # da backend/, non da src/
```

Vanno esportate le variabili `DB_*` che puntano a un MySQL raggiungibile, oppure
si accettano i default (`db:3306`), che in locale funzionano solo con una voce
corrispondente in `/etc/hosts`. Senza container il backend serve solo le API e
la documentazione: per le pagine serve il proxy di compose.

L'immagine del frontend si verifica da sola, senza backend né database:

```bash
docker build -t menu-frontend:locale frontend
frontend/verifica_immagine.sh menu-frontend:locale
```

Lo script avvia l'immagine come nel cluster (root filesystem in sola lettura,
nessuna capability, utente 101) e controlla pagine, `Cache-Control`, `304`,
`404` e che le pagine non chiamino `fetch()` direttamente.

Quella del backend si verifica contro un MySQL usa e getta, nella versione
scritta nel chart:

```bash
docker build -t menu:locale backend
backend/verifica_immagine.sh menu:locale
```

Lo script applica tutte le migrazioni a un database vuoto, le rilancia (la
seconda volta non devono fallire), poi avvia l'app e controlla sonda, API e
documentazione, sempre con le restrizioni del cluster. È ciò che trova gli
errori che SQLite nei test non può vedere.

### Controlli automatici

Su ogni PR e su ogni push a `main`, `ci.yml` fa girare quattro controlli in
parallelo: ruff e pytest, le verifiche delle due immagini, il chart
(`helm lint --strict` e `helm template`). Sono definiti una volta sola in
`controlli.yml`, che richiama anche `publish.yml`: una release passa dagli
stessi controlli delle PR. Per unire su `main` devono essere tutti verdi.

Si possono lanciare in locale: test, linter e immagini con i comandi di questa
sezione, il chart con:

```bash
helm repo add bjw-s https://bjw-s-labs.github.io/helm-charts/
helm dependency build deploy/chart
helm lint deploy/chart --strict
helm template menu deploy/chart --set ingress.main.enabled=true
```

### Scansione delle immagini

`scansione.yml` costruisce le due immagini senza cache e le controlla con
Trivy: su ogni PR, ogni lunedì su `main` e a mano (Actions > scansione > Run
workflow). Fallisce solo per falle `HIGH` o `CRITICAL` **che hanno già una
correzione**. Controlla ciò che si costruirebbe oggi, non le immagini già
rilasciate: per portare una correzione nel cluster serve una release.
**Limite:** Trivy vede i pacchetti Alpine e quelli Python installati con pip,
non l'interprete Python, che nell'immagine ufficiale è compilato dai sorgenti:
una sua falla non fa fallire la scansione. Il tag `python:3.12-alpine3.24`
segue l'ultima 3.12 a ogni ricostruzione.
In un repository pubblico GitHub spegne le esecuzioni programmate dopo 60
giorni senza attività: si riaccendono dalla pagina del workflow.

**Blocca la release, non il merge** (scelta voluta): una falla pubblicata oggi
non deve fermare PR che non c'entrano, ma non deve finire in una versione
nuova. Per questo i suoi job non sono fra i controlli obbligatori di `main`,
mentre `publish.yml` la richiama e, se fallisce, non pubblica né immagini né
chart (la release su GitHub e il tag restano).

Se ferma una release si corregge, o si annota l'eccezione, con una PR su
`main`. Rilanciare il workflow della release non basta: usa lo stesso commit,
quindi gli stessi Dockerfile e lo stesso `.trivyignore` (serve solo se la
correzione è arrivata da fuori, per esempio un pacchetto Alpine pubblicato
dopo). Dopo il merge si pubblica una release con un numero nuovo, oppure si
cancellano la release e il tag e si ricreano sul commit nuovo: spostare il tag
o modificare la release non fa ripartire il workflow.

Quando fallisce, la tabella nel log dice pacchetto, versione installata,
versione corretta e identificativo (CVE):

1. **Pacchetto Python**: si alza la versione in `backend/requirements.txt`,
   seguendo la procedura in testa al file.
2. **Pacchetto Alpine**: i Dockerfile fanno già `apk upgrade`, quindi di solito
   basta rilanciare la scansione.
3. **nginx**: si alza il tag nel `FROM`, restando in 1.30.
4. **Non si può correggere subito** (la correzione non è ancora nell'immagine
   base, o rompe qualcosa): si annota in [.trivyignore](.trivyignore), con il
   motivo sulla riga sopra e una scadenza:

```text
# nginx: 1.30.x corretta non ancora pubblicata nell'immagine base
CVE-2026-12345 exp:2027-01-31
```

L'eccezione vale per entrambe le immagini. Alla scadenza la falla torna a far
fallire la scansione: si corregge, oppure si rinnova spiegando perché.

La stessa scansione in locale, sull'immagine costruita come nella sezione
precedente:

```bash
TRIVY=$(sed -n 's/^ *version: v//p' .github/workflows/scansione.yml)
docker save -o menu.tar menu:locale
docker run --rm -v "$PWD:/lavoro:ro" -w /lavoro "aquasec/trivy:$TRIVY" image \
  --input menu.tar --scanners vuln --severity HIGH,CRITICAL \
  --ignore-unfixed --exit-code 1
rm menu.tar
```

Per il frontend si ripete con `menu-frontend:locale` al posto di `menu:locale`.

Gli aggiornamenti li propone Dependabot ([dependabot.yml](.github/dependabot.yml)),
ogni lunedì. Python resta 3.12, nginx 1.30 e MySQL 8.4: per cambiare serie si
modifica a mano anche la regola `ignore`. Non propone una versione nuova di
Alpine (il `3.24` nel `FROM`) né di Trivy (`version` in `scansione.yml`, da cui
la legge anche il comando locale qui sopra): si alzano a mano. Non vede nemmeno
il JavaScript di Scalar (`SCALAR_JS_URL` in
[documentazione.py](backend/src/documentazione.py)): anche quella versione si
alza a mano. In `requirements.txt` alza le versioni già elencate ma non rifà il
`pip freeze`: se un aggiornamento porta una dipendenza indiretta nuova, va
aggiunta a mano. La verifica dell'immagine del backend confronta il
`pip freeze` con quel file e fallisce finché non coincidono.

### Test e qualità

```bash
cd backend
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt -r requirements-dev.txt

./.venv/bin/python -m pytest              # tutti i test
./.venv/bin/python -m pytest -k duplicato # per nome
./.venv/bin/ruff check .                  # linter
./.venv/bin/ruff check --fix .
```

I test girano su **SQLite in memoria**: non serve un database avviato e ogni
test parte da uno stato pulito. `tests/conftest.py` documenta tre dettagli senza
i quali i test sembrerebbero funzionare senza verificare nulla:

- **`poolclass=StaticPool`** — un database SQLite in memoria vive dentro la
  singola connessione che lo ha creato. Con il pool normale ogni nuova
  connessione vedrebbe un database vuoto, e il sintomo sarebbe un
  `no such table` apparentemente casuale.
- **`check_same_thread=False`** — `TestClient` esegue l'app in un thread diverso
  da quello del test.
- **`PRAGMA foreign_keys=ON`** — SQLite **non applica le foreign key** se non
  glielo si chiede, a ogni connessione. Senza, il test «eliminare un piatto
  usato in un menù lo stacca» passerebbe in verde anche senza il distacco,
  che è proprio ciò che evita la violazione: un test che non può fallire non
  è un test.

**Cosa SQLite non cattura:** `VARCHAR` troppo corti, differenze di collation
(MySQL è case-insensitive di default, SQLite no) e soprattutto gli errori
`Unknown column`. La verifica sullo stack reale resta indispensabile:

```bash
curl -s localhost:8000/menu/elenco-piatti | head -c 200   # attraverso il proxy
curl -I localhost:8000/piatti.html                         # dal frontend
curl -I localhost:8000/docs/scalar                         # dal backend
docker compose exec app python3 -c \
  "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/health/ready').status)"
```

`/health` non passa dal proxy, per questo l'ultima verifica gira dentro il
container del backend.

Il linter è configurato in `ruff.toml` con `target-version = "py312"`, cioè la
versione dell'**immagine** e non quella della macchina di sviluppo: è ciò che
evita di introdurre costrutti che in produzione non girerebbero.

---

## Esecuzione su Kubernetes

Due deploy indipendenti.

**Laboratorio** — manifest scritti a mano in
[kubernetes-lab](https://github.com/MartinaZelli/kubernetes-lab), cartella
`manifests/`, con l'immagine `:v2` (API e pagine insieme, precedente alla
separazione) e `popola_db.py` lanciato da un Job.

**Cluster homelab** — chart Helm in `deploy/chart/`, installato da Flux:

- un Deployment `menu` (uid 1000, root filesystem in sola lettura, sonde su
  `/health/*`) con l'initContainer `migrate` (`python3 -m src.migrazioni`);
- un Deployment `menu-frontend` (nginx, uid 101, root filesystem in sola
  lettura con un `emptyDir` su `/tmp`, sonde su `/index.html`) e il suo
  Service sulla 8080;
- uno StatefulSet `menu-mysql` (MySQL 8.4 LTS, uid 999) con il PVC
  `menu-mysql-data`, conservato anche se il chart viene disinstallato;
- l'Ingress, disattivato nel chart: il nome host lo decide il cluster. I
  percorsi sono quelli della tabella in «Instradamento per percorso»; se il
  cluster sovrascrive `ingress.main.hosts`, deve riportarli tutti e quattro;
- un Secret `menu-secrets` (chiavi `root-password`, `db-password`) che il
  chart **non** crea: lo fornisce il cluster, cifrato con SOPS;
- un CronJob `menu-backup`, spento di default: vedi
  [Backup del database](#backup-del-database);
- le NetworkPolicy, che il chart **non** crea: senza, ogni pod del cluster
  può chiamare il backend saltando l'Ingress (e la sua autenticazione) e
  aprire connessioni a MySQL. Le fornisce il cluster e devono lasciar passare
  solo l'Ingress controller verso `menu` e `menu-frontend`, e verso MySQL solo
  il pod `menu` e, quando il backup è acceso, il pod del backup (etichetta
  `app.kubernetes.io/controller: backup`).

Immagini e chart si pubblicano **pubblicando una GitHub release**: dopo il
merge su `main` si crea il tag `vX.Y.Z` (ammesso un suffisso di prerelease,
per esempio `v1.3.0-rc1`) e la release. Il workflow `publish.yml` rifiuta un
tag in un altro formato o il cui commit non è su `main`, esegue gli stessi
controlli delle PR (`controlli.yml`) e la
[scansione delle immagini](#scansione-delle-immagini), costruisce le immagini amd64
`ghcr.io/martinazelli/menu:vX.Y.Z` e `ghcr.io/martinazelli/menu-frontend:vX.Y.Z`
(taggate esattamente come la release, nessun `latest`) e pubblica il chart
`oci://ghcr.io/martinazelli/charts/menu` con versione `X.Y.Z`, senza `v`
perché Helm vuole SemVer; il suo `appVersion` è `vX.Y.Z`, quindi il chart
installa le immagini della stessa release. Mai su push a `main`. GHCR crea i pacchetti nuovi come privati: dopo la prima release
`menu-frontend` va reso pubblico una volta, dalle impostazioni del pacchetto.

### Migrazioni invece di `popola_db.py`

Nel cluster il database lo gestisce Alembic, non `popola_db.py`.
`sincronizza()` allinea il database al dataset e quindi **cancella i piatti
aggiunti dall'interfaccia**; se uno di quei piatti è usato in un menu salvato
la cancellazione viola la foreign key e il popolamento fallisce. Lanciato a
ogni release, avrebbe bloccato ogni aggiornamento.

Le migrazioni in `src/migrations/versions/` invece:

- `0001` crea solo le tabelle mancanti;
- `0002` inserisce solo i piatti e le macro mancanti (copia congelata del
  dataset al 2026-12-06), senza aggiornare né cancellare;
- `0003` aggiunge `pasti_salvati.proteina_manuale` e `0004`
  `pasti_salvati.ruolo`: colonne NULLABLE, compatibili con la versione
  precedente, aggiunte solo se mancano;
- `0005` crea le tabelle di ingredienti, ricette e lista della spesa e le
  colonne `persone`: anche lei solo ciò che manca;
- `0006` (solo dati) rinomina la "Vellutata con formaggio" in "Vellutata di
  zucca con formaggio", sposta la "Torta salata ricotta e spinaci" da legumi a
  latticini, aggiunge 7 vellutate e inserisce catalogo e ricette **solo per i
  piatti che non ne hanno ancora una**: una ricetta scritta dall'utente non
  viene sovrascritta. Le ricette vengono dalla bozza in
  [backend/bozze_ricette/ricette.py](backend/bozze_ricette/ricette.py), che controlla le
  calorie di ogni piatto (`./.venv/bin/python bozze_ricette/ricette.py`);
- `0007` aggiunge `piatti.vuole_contorno` (NULLABLE, solo se manca) e mette "no"
  ai 47 piatti che hanno già le verdure, solo dove nessuno ha ancora scelto;
- Alembic registra in `alembic_version` cosa è già applicato: rieseguirle
  (a ogni riavvio del pod) non fa nulla.

Insieme **adottano** un database già creato da `popola_db.py`: un laboratorio
può passare alle migrazioni impostando `POPOLA_DB_ABILITATO=false` e lanciando
`python3 -m src.migrazioni`.

Un piatto nuovo nel dataset = una revisione nuova. Una colonna nuova in un
modello = una revisione nuova: il test
`test_lo_schema_delle_migrazioni_coincide_con_i_modelli_orm` fallisce finché
non c'è.

### Backup del database

Si accende nei valori del chart (nel homelab, sotto `spec.values`
dell'HelmRelease):

```yaml
backup:
  enabled: true
  schedule: "0 3 * * *"  # ora di Europe/Rome
  keep: 30               # quanti dump riusciti tenere
```

Ogni notte il CronJob `menu-backup` scrive un `menu-<data e ora UTC>.sql.gz` sul
volume `menu-backup` e, **solo se il dump è completo**, cancella i più vecchi
oltre `keep`. Il limite è un numero di dump e non di giorni: se il backup smette
di funzionare, le copie vecchie restano. Il volume è conservato anche se il
chart viene disinstallato.

`persistence.backup.storageClass` e `.size` si scelgono **prima della prima
accensione**. Con `local-path` cambiare `size` dopo fa fallire l'upgrade (`only
dynamically provisioned pvc can be resized`) e MySQL continua a girare; una
`storageClass` inesistente alla prima accensione lascia MySQL `Pending` e l'app
ferma (i dati restano intatti).

Per recuperare:

**1. Torna ai valori di prima.**

Con Flux (homelab) riporta com'erano, nel repo che contiene l'HelmRelease, **solo
i valori del backup** (`backup` e `persistence.backup`), poi unisci. `git revert`
va bene solo se quel commit non cambiava altro: se aggiornava anche la versione
del chart, tornerebbe indietro anche l'app, che può non partire su un database
già migrato. **Non usare `helm rollback`**: fallisce con
`conflict ... with "helm-controller"`, perché quei campi li gestisce Flux. Non
serve sospenderlo. Controlla che i valori siano arrivati nel cluster:

```bash
kubectl -n menu get helmrelease menu \
  -o jsonpath='{.spec.values.backup}{"\n"}{.spec.values.persistence.backup}{"\n"}'
```

Devi vedere i valori di prima (righe vuote se prima non c'erano). Se vedi ancora
quelli guasti **non andare avanti**: Flux può applicare la modifica solo quando
smette di aspettare quella precedente, nel homelab fino a circa 20 minuti.

Senza Flux torna all'ultima revisione buona **con la stessa versione del chart**
(colonna `CHART`). Il numero va sempre indicato: senza, Helm va alla revisione
corrente meno una, che può essere quella guasta. Un upgrade lanciato senza
`--wait` risulta `deployed` anche se non funziona.

```bash
helm -n menu history menu
helm -n menu get values menu --revision NUMERO   # i valori di quella revisione
helm rollback menu NUMERO -n menu
```

Se nessuna revisione buona ha quella versione del chart, non fare il rollback:
rilancia `helm upgrade` con la versione attuale e `backup.enabled=false`.

**2. Guarda MySQL.** Se è `1/1`, non c'è altro da sbloccare: vai al punto 4.

```bash
kubectl -n menu get pod menu-mysql-0
```

**3. Sbloccalo.** Prima controlla che lo StatefulSet non chieda più il volume
`backup`:

```bash
kubectl -n menu get statefulset menu-mysql \
  -o jsonpath='{.spec.template.spec.volumes[*].name}{"\n"}'
```

Se `backup` c'è ancora: con Flux, sta finendo l'upgrade guasto, aspetta che scada
il suo timeout (nel homelab 15 minuti); senza Flux, la revisione scelta aveva il
backup acceso, torna al punto 1. Poi il pod va cancellato, perché non si
sostituisce da solo:

```bash
kubectl -n menu delete pod menu-mysql-0
# cancella il volume dei backup SOLO se è Pending: se è Bound contiene i dump
[[ $(kubectl -n menu get pvc menu-backup -o jsonpath='{.status.phase}') == Pending ]] &&
  kubectl -n menu delete pvc menu-backup
```

Finché il pod è fermo, Flux ripete il rollback senza arrendersi: cancellato il
pod, riesce il tentativo in corso o quello successivo.

**4. Controlla e riaccendi.** Aspetta che MySQL sia `1/1` (con Flux anche
l'HelmRelease `READY True`), poi riaccendi il backup con i valori corretti.

```bash
kubectl -n menu get pod menu-mysql-0
kubectl -n menu get helmrelease menu   # solo con Flux
```

**Il PVC `menu-mysql-data` non va mai toccato**: è il database.

⚠️ Il volume sta sullo stesso disco del database: protegge dagli errori, **non
dalla rottura del disco**. La copia fuori dal nodo non è compito del chart: la
farà [homelab#28](https://github.com/Orfeo42/homelab/issues/28) per tutte le
applicazioni, e nel frattempo una copia quotidiana va su un PC di casa.

Da sapere prima di accenderlo:

- accenderlo (o spegnerlo) **riavvia MySQL una volta**, perché anche lui monta
  il volume, in sola lettura: serve a elencare e ripristinare i dump;
- se il cluster filtra il traffico verso MySQL con una NetworkPolicy, va ammesso
  anche il pod con etichetta `app.kubernetes.io/controller: backup`.

#### Backup a mano

Utile prima di un aggiornamento che contiene una migrazione:

```bash
JOB=backup-a-mano-$(date +%s)
kubectl -n menu create job --from=cronjob/menu-backup "$JOB"
kubectl -n menu wait --for=condition=complete "job/$JOB" --timeout=15m
kubectl -n menu logs "job/$JOB"   # deve finire con "Backup riuscito: ..."
```

Se il Job fallisce, `wait` non se ne accorge e resta in attesa fino al timeout:
guarda `kubectl -n menu get job` da un altro terminale.

#### Capire se è fallito

Nessuno avvisa: va guardato.

```bash
# data dell'ultimo backup riuscito
kubectl -n menu get cronjob menu-backup -o jsonpath='{.status.lastSuccessfulTime}{"\n"}'
kubectl -n menu get jobs
kubectl -n menu logs job/NOME-DEL-JOB
```

Kubernetes tiene solo gli ultimi 3 Job falliti. Se un Job supera i 15 minuti
in tutto viene interrotto e i suoi log vanno persi.

#### Ripristino

⚠️ **Se il volume di MySQL è andato perso**, il pod riparte vuoto, `migrate`
ricrea tabelle e piatti iniziali e il backup notturno **riesce, ma senza i tuoi
dati**: in 30 notti i dump buoni sparirebbero. La prima cosa da fare è sempre il
passo 1, e il dump da scegliere è di **prima del guasto**, mai "l'ultimo".

**1. Ferma il backup e Flux.** Con Flux attivo il chart tornerebbe alla
configurazione normale a metà del lavoro (senza Flux salta la prima riga).

```bash
flux suspend helmrelease menu -n menu
kubectl -n menu patch cronjob menu-backup -p '{"spec":{"suspend":true}}'
```

**2. Scegli il dump.** I nomi sono in ora UTC.

```bash
kubectl -n menu exec menu-mysql-0 -- ls -l /backup
F=menu-20261226T020000Z.sql.gz   # quello scelto
```

Per controllare che contenga i tuoi dati, caricalo in un database di prova e
conta le righe (piatti iniziali a parte, `settimane` e `pasti_salvati` sono i
menu salvati da te):

```bash
kubectl -n menu exec menu-mysql-0 -- bash -c '
  set -euo pipefail
  export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"
  mysql -uroot -e "DROP DATABASE IF EXISTS menu_prova; CREATE DATABASE menu_prova"
  zcat "/backup/$1" | mysql -uroot menu_prova
  for t in piatti settimane pasti_salvati liste_spesa; do
    echo "$t: $(mysql -uroot -N menu_prova -e "SELECT COUNT(*) FROM $t")"
  done
  mysql -uroot -e "DROP DATABASE menu_prova"
' -- "$F"
```

**3. Metti da parte sul PC il dump scelto e lo stato attuale**, anche se
rovinato: il passo 5 lo cancella.

```bash
kubectl -n menu exec menu-mysql-0 -- cat "/backup/$F" > "$F"
kubectl -n menu exec menu-mysql-0 -- bash -c 'MYSQL_PWD="$MYSQL_PASSWORD" \
  mysqldump --single-transaction --no-tablespaces -u menu menu' | gzip > stato-attuale.sql.gz
# entrambe le ultime righe devono iniziare con "-- Dump completed"
zcat "$F" | tail -n 1
zcat stato-attuale.sql.gz | tail -n 1
```

**Non andare avanti senza aver visto le due righe**: una copia può essere troncata
anche se il comando non ha segnalato errori. Se manca per `$F`, rifai la copia o
scegli un altro dump. Se manca per lo stato attuale, riprova; può dipendere dal
database rovinato, e allora decidi sapendo che dopo il passo 5 non si torna
indietro.

**4. Ferma l'app.**

```bash
kubectl -n menu scale deployment menu --replicas=0
kubectl -n menu wait --for=delete pod -l app.kubernetes.io/controller=menu --timeout=2m
```

**5. Ripristina.** Il database viene svuotato prima: altrimenti le tabelle nate
dopo il dump resterebbero, e la migrazione che le crea fallirebbe. Se il comando
si interrompe il database è a metà: **rilancialo per intero**.

```bash
kubectl -n menu exec menu-mysql-0 -- bash -c '
  set -euo pipefail
  export MYSQL_PWD="$MYSQL_PASSWORD"
  gzip -t "/backup/$1"
  mysql -u menu -e "DROP DATABASE IF EXISTS menu; CREATE DATABASE menu"
  zcat "/backup/$1" | mysql -u menu menu
  echo "RIPRISTINO COMPLETATO"
' -- "$F"
```

Se il volume dei backup non c'è più e hai solo una copia sul PC (qui `$F`), il
dump si passa dallo standard input. Controlla prima che sia intero: l'ultima riga
deve iniziare con `-- Dump completed`.

```bash
zcat "$F" | tail -n 1
kubectl -n menu exec -i menu-mysql-0 -- bash -c '
  set -euo pipefail
  export MYSQL_PWD="$MYSQL_PASSWORD"
  mysql -u menu -e "DROP DATABASE IF EXISTS menu; CREATE DATABASE menu"
  zcat | mysql -u menu menu
  echo "RIPRISTINO COMPLETATO"
' < "$F"
```

**6. Riavvia.** All'avvio `migrate` porta lo schema del dump alla versione
dell'app.

Se stai ripristinando **per colpa di una migrazione**, non eseguire ancora
questi due comandi: la rieseguiresti. Riporta prima il chart alla versione
precedente nel repository del cluster e controlla che Flux l'abbia letta: la
colonna `REVISION` di `flux get source oci menu -n menu` deve mostrare la
versione vecchia (per non aspettare l'intervallo: `flux reconcile kustomization
apps --with-source`). Solo allora lancia `flux resume helmrelease menu -n menu`,
altrimenti Flux potrebbe ritentare la versione nuova sul database. Quando `flux
get helmrelease -n menu` mostra installata quella vecchia, esegui i due comandi.

I passi con Flux non sono stati provati sul cluster vero.

```bash
kubectl -n menu scale deployment menu --replicas=1
kubectl -n menu rollout status deployment menu
```

**7. Riaccendi il backup e Flux**, solo dopo aver controllato dall'app che i
dati ci sono.

```bash
kubectl -n menu patch cronjob menu-backup -p '{"spec":{"suspend":false}}'
flux resume helmrelease menu -n menu
```

### Immagine `:v2` del laboratorio

Immagine pubblicata su GHCR:

```
ghcr.io/martinazelli/menu:v2
```

⚠️ `:v2` contiene API **e** pagine, come prima della separazione, e il
laboratorio la usa così (un solo Deployment, pagine sulla 8000). Da `main` non
si costruisce più un'immagine del genere: `backend/Dockerfile` produce solo le
API. Ricostruire `:v2` da `main` lascerebbe il laboratorio senza interfaccia;
va fatto solo dopo aver aggiunto al laboratorio il frontend e l'instradamento
per percorso (vedi `NOTE_LAB.md`).

Le immagini versionate si costruiscono con la revisione git impressa nelle
label OCI:

```bash
docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) -t menu:locale backend
docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) -t menu-frontend:locale frontend
```

Per sapere da quale commit viene un'immagine:

```bash
docker inspect ghcr.io/martinazelli/menu:v2 \
  --format '{{index .Config.Labels "org.opencontainers.image.revision"}}'
```

Le label OCI sono **in fondo** a entrambi i Dockerfile di proposito: `revision` cambia a ogni
commit, e ogni istruzione modificata invalida tutti i layer successivi. In cima
costringerebbe a rifare `apk add` e `pip install` a ogni build.

---

## Comportamento di `popola_db.py`

Non è un semplice "inserisci tutto": **sincronizza** l'anagrafica verso lo stato
descritto in `data_piatti.py`.

- attende il database, ritentando **30 volte a distanza di 5 secondi** (150
  secondi in tutto, configurabili con `DB_RETRY_TENTATIVI` e `DB_RETRY_ATTESA`).
  Erano 10 tentativi, cioè 50 secondi, ma un MySQL al **primo** avvio — quando
  deve ancora inizializzare il volume dei dati — impiega regolarmente più di due
  minuti: lo script si arrendeva prima che il database fosse pronto;
- crea le tabelle mancanti con `Base.metadata.create_all()`;
- indicizza i piatti esistenti per **coppia `(nome, proteina)`**, aggiorna quelli
  presenti, aggiunge i nuovi e **cancella quelli non più nel dataset**;
- **svuota `pasti_salvati` a ogni esecuzione** (disattivabile con
  `POPOLA_DB_SVUOTA_STORICO=false`);
- **esce con codice 1** se qualcosa fallisce.

### Perché lo svuotamento dello storico è strutturale

Non è solo una comodità. `PastoSalvatoDB.piatto_id` è una foreign key **senza
`ON DELETE`**: finché un menù salvato referenzia un piatto, quel piatto non è
cancellabile. È lo svuotamento a rendere possibile la rimozione dei piatti
obsoleti.

Conseguenza diretta: con `POPOLA_DB_SVUOTA_STORICO=false`, un piatto tolto dal
dataset ma già usato in un menù salvato fa fallire la sincronizzazione con
`IntegrityError`. È il motivo per cui lo svuotamento resta il comportamento
predefinito, nonostante cancelli lo storico.

### Il codice di uscita

Prima l'eccezione veniva stampata e il processo terminava comunque con `0`:
Docker e un Job Kubernetes consideravano il popolamento riuscito, e si otteneva
un **deploy verde su un database vuoto**.

La riga `Sincronizzazione database completata.` resta un contratto: la procedura
di verifica documentata nel laboratorio Kubernetes la cerca testualmente nei log.

---

# Punti critici e fragilità

## Risolti in questo consolidamento

Restano documentati perché i due laboratori possono ancora girare codice
precedente, e perché i test che li coprono non vanno rimossi.

| Difetto | Sintomo | Correzione |
|---|---|---|
| Indice dei piatti sul solo nome | Le modifiche a un piatto omonimo finivano sulla riga sbagliata e andavano perse; rimuovere una variante non la cancellava. **Il conteggio restava 166**, ed è per questo che non si notava | chiave `(nome, proteina)` |
| Errori di popolamento ingoiati | Uscita con codice 0 su un database vuoto: deploy verde, Job `Completed` | `sys.exit(1)` |
| Attesa del database troppo breve | 10 tentativi × 5s = 50s, contro i oltre 2 minuti di un MySQL al primo avvio | 30 tentativi, configurabili |
| `tipologia` scartata in scrittura | Ogni piatto aggiunto dall'interfaccia risultava un «primo» | valore rispettato, e selettore aggiunto al modulo |
| `id` obbligatorio in inserimento | Il frontend inviava `id: 0` per aggirare il vincolo | schema `PiattoCreate` |
| Campo `descrizione` inesistente | L'API restituiva sempre `null` | campo rimosso (**non** colonna aggiunta) |
| `DELETE` su piatto referenziato | 500 non gestito; un id inesistente rispondeva 200 «deleted» | 409 e 404 |
| `stagione` non `Optional` | Una sola riga con `stagione` NULL faceva fallire con 500 l'**intera** `/menu/elenco-piatti` | `Optional` negli schemi di lettura |
| Assenza di `/health` | Probe Kubernetes non configurabili | `/health/live` e `/health/ready` |
| Configurazione duplicata | Due copie da tenere allineate a mano, con default sbagliati e invisibili | `src/config.py` + diagnostica all'avvio |
| Blocchi persi al salvataggio | L'utente bloccava un piatto, lo vedeva col lucchetto, salvava, e nel database finiva quello vecchio | i blocchi vengono fusi nel payload |
| Filtro stagione | Con "inverno" restavano 10 piatti su 166 e uscivano segnaposto "Manca pesce"; "mezza stagione" non selezionabile | stagioni a scelta multipla, `generico` compreso |
| Data in UTC nel frontend | `toISOString()`: tra mezzanotte e l'una il giorno risultava quello prima | date in ora locale (`comune.js`) |
| Nomi dei piatti in `innerHTML` senza escape | Un nome con `<` rompeva la pagina (ed era un'iniezione di HTML) | `escapeHtml()` su ogni valore |
| Pagine vecchie dopo un rilascio | Nessun `Cache-Control`: il browser teneva le pagine per giorni | `Cache-Control: no-cache` sui file statici (oggi in `frontend/nginx.conf`) |
| Errori del server ignorati dal generatore | Un 422 svuotava la tabella senza spiegazioni | messaggio d'errore, tabella intatta |

## Ancora aperti

### Nessuna autenticazione

L'applicazione non ha autenticazione: scrittura, modifica ed eliminazione sono
aperte a chiunque la raggiunga (nel lab Kubernetes il Service è un `NodePort`
su 30080). Nel cluster homelab l'accesso è protetto **davanti** all'app, con
un Middleware `basicAuth` di Traefik sull'Ingress: è il cluster a decidere chi
entra, come per le altre applicazioni. Il Middleware controlla solo chi passa
dall'Ingress: gli altri pod li fermano le NetworkPolicy del cluster.

### Dipendenze fissate

`requirements.txt` fissa con `==` tutte le versioni, comprese le dipendenze
indirette. Prima i pacchetti erano senza versione, e due build dello stesso
commit producevano immagini diverse a seconda della cache di Docker: è
successo davvero, con starlette 1.6.0 da una cache di mesi prima contro la
1.10.0 di una build pulita. La procedura di aggiornamento è in testa al file.

Un caso concreto già evitato quando le versioni non erano fissate: `src/database.py` importava `declarative_base` da
`sqlalchemy.ext.declarative`, un alias legacy che emette già oggi un
`MovedIn20Warning` e che sparisce in SQLAlchemy 2.1. Senza versioni fissate
sarebbe diventato un `ImportError` all'avvio, senza preavviso e senza che nulla
fosse cambiato nel codice.

⚠️ **`cryptography` non va rimosso** «perché non sembra usato»: MySQL 8 usa
`caching_sha2_password` e senza quel pacchetto PyMySQL non riesce ad
autenticarsi. È un errore a runtime, non a build.

### Immagine del backend sovradimensionata e container root

L'immagine del backend pesava **567 MB** (151 MB compressi, misura precedente
alla separazione) e non ha alcuna istruzione `USER`.
Il Dockerfile installa `gcc`, `g++`, `musl-dev` e le librerie di sviluppo
MariaDB, che restano nell'immagine finale anche dopo la build — ma PyMySQL è
**puro Python** e `cryptography` distribuisce da anni wheel precompilate per
Alpine.

Correzione prevista: verificare se il blocco `apk add` sia del tutto superfluo,
poi build multi-stage e utente non privilegiato (`USER` **dopo** i `pip install`,
altrimenti il build fallisce per permessi).

### L'applicazione non crea mai le tabelle

`init_db()` esiste in `src/database.py` ma **non è chiamato da nessuno**: solo
`popola_db.py` esegue `create_all`. È una scelta corretta — due repliche che
fanno DDL in parallelo sono una pessima idea — ma è una dipendenza d'ordine
implicita: senza il popolamento, l'app parte e ogni richiesta va in 500 con
`Table 'piatti' doesn't exist`.

### Accoppiamento fra enum e dati già scritti

Modificare un `value` in `src/enums.py` senza migrare i record esistenti non
produce un errore immediato, ma fa fallire i confronti su stringa in
`service.py`: i piatti con il vecchio valore smettono di essere selezionabili e
il menù si riempie di segnaposto «Manca …».

### Il sentinella `id=999` non è a prova di crescita

`popola_db` inserisce i piatti con id **espliciti** 1-173, quindi
l'`AUTO_INCREMENT` riparte da 174. Servirebbero 826 piatti aggiunti
dall'interfaccia perché uno reale ottenga l'id 999 e venga scambiato per un
segnaposto. Improbabile, ma la soluzione pulita (un flag booleano) costa poco.

Effetto collaterale correlato: **un piatto aggiunto dall'interfaccia viene
cancellato al successivo `popola_db`**, perché non è in `data_piatti.py` e
finisce fra gli obsoleti.

---

# Da fare

## Fatto

- [x] Endpoint `/health/live` e `/health/ready` per le sonde Kubernetes
- [x] Chiave `(nome, proteina)` in `popola_db.py`
- [x] `sys.exit(1)` sugli errori di popolamento
- [x] Rispettare `tipologia` in `POST /menu/aggiungi-piatto` (backend e frontend)
- [x] Schema `PiattoCreate` per togliere l'`id` fittizio
- [x] Campo `descrizione` rimosso dal modello (la colonna **non** è stata aggiunta)
- [x] `DELETE /menu/elimina-piatto/{id}`: 404 e 409 al posto del 500
- [x] Test automatici (pytest su SQLite in memoria) e linter (ruff)
- [x] Configurazione del database in un punto solo, con diagnostica all'avvio
- [x] Attesa del database allungata e resa configurabile
- [x] Storico dei menù: elenco, dettaglio, modifica, copia su un'altra data, eliminazione
- [x] Inserimento di più piatti insieme; modifica dei piatti con distacco dallo storico
- [x] Filtri dell'elenco piatti (ricerca, proteina, stagione, tipologia, ordinamento)
- [x] Stagioni a scelta multipla, settimana da qualunque giorno
- [x] Contorni nel menù, separati dalla pietanza e abbinati a coppie
- [x] Vista smartphone
- [x] Ricette (ingredienti per persona), persone per settimana e per pasto,
  lista della spesa salvata

## Da fare

- [ ] Dockerfile multi-stage e utente non-root
- [x] Versioni fissate in `requirements.txt`
- [x] CORS tolto: pagine e API stanno sulla stessa origine
- [ ] Autenticazione nell'applicazione (nel cluster homelab c'è il `basicAuth` di Traefik)
- [ ] Stagione dei contorni nel dataset (oggi tutti `generico`, quindi la ignorano)
- [x] Ricette dei piatti del dataset (migrazione `0006`; `popola_db.py` non le inserisce)
- [ ] Lista della spesa: spuntare le voci, aggiungere voci libere, confezioni, reparti
- [ ] Lista della spesa in una finestra **spostabile** (trascinandola si legge il
  menu sotto), oppure aperta **di lato** al menu
- [ ] Lista della spesa: per ogni voce un dettaglio **richiudibile** con i piatti
  (e i pasti) in cui serve
- [ ] Sostituire il sentinella `id=999` con un flag esplicito
- [ ] Preservare i piatti aggiunti dall'interfaccia fra un popolamento e l'altro
  (risolto nel cluster con le migrazioni; `popola_db.py` li cancella ancora)
- [ ] Scegliere una licenza (senza file `LICENSE` il codice è "tutti i diritti
  riservati" anche in un repo pubblico)

## Nei laboratori

Da fare **a mano**, nei rispettivi repo — la traccia completa è in `NOTE_LAB.md`
(non versionato):

- [ ] Kubernetes: `readinessProbe` e `livenessProbe` in `20-web-deployment.yaml`
- [ ] Ansible: `LB_CHECK_PATH` da `/piatti.html` a `/health/ready`
- [ ] Prima di aggiornare l'immagine: le colonne `proteina_manuale`, `ruolo`,
  `persone` e `vuole_contorno` (migrazioni 0003/0004/0005/0007), che
  `popola_db.py` non aggiunge a un database esistente
- [ ] Attenzione: senza `imagePullPolicy` i nodi tengono `:v2` in cache, e il
  ruolo Ansible gira con `build: policy` — in entrambi i casi il codice nuovo
  può non arrivare mai, senza alcun errore
