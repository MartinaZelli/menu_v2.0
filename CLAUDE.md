# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Regola primaria: i due laboratori NON si toccano

Questo progetto è di **appoggio** a due laboratori di studio, che vivono in repo
separati:

- `/home/topina/Sviluppo/ansible_ubuntu_docker_menu` — clona il branch indicato
  da `GIT_VERSION` (oggi `feature/implementazioni`) e fa `docker compose up`
- `/home/topina/Sviluppo/kubernetes-lab` — consuma `ghcr.io/martinazelli/menu:v2`

**Non modificarli mai.** Sono materiale di studio: i passaggi vanno fatti a mano,
uno alla volta, per assimilarli. Quando una modifica a `menu_v2.0` richiede un
intervento là, va annotata in **`NOTE_LAB.md`** (file non versionato, nella
radice) e lasciata a chi studia.

## Comandi

```bash
# Ambiente di sviluppo
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt -r requirements-dev.txt

# Test (SQLite in memoria, nessun database richiesto)
./.venv/bin/python -m pytest
./.venv/bin/python -m pytest tests/test_popola_db.py -v      # un singolo file
./.venv/bin/python -m pytest -k "duplicato"                  # per nome

# Linter
./.venv/bin/ruff check .
./.venv/bin/ruff check --fix .

# Avvio locale (richiede un MySQL raggiungibile)
python3 main.py                      # uvicorn su 0.0.0.0:8000

# Popolamento del DB (processo separato, NON eseguito dall'app; usato da
# compose e dai lab). Allinea il DB al dataset: cancella i piatti non presenti.
PYTHONPATH=. python3 popola_db.py

# Migrazioni Alembic (usate dal cluster homelab come initContainer):
# schema + dati iniziali, inseriscono solo cio' che manca, non cancellano.
python3 -m src.migrazioni

# Chart Helm (deploy/chart): dipendenze, lint, render
helm dependency build deploy/chart
helm lint deploy/chart --strict
helm template menu deploy/chart --set ingress.main.enabled=true

# Stack containerizzato
docker compose up --build            # richiede un .env nella radice, con HOST_IP
docker compose run --rm popola-db

# Build per GHCR con la revisione git nelle label OCI
docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) -t ghcr.io/martinazelli/menu:v2 .
```

Verifica manuale delle API: `http://localhost:8000/docs`.

## Vincoli inviolabili

Rompere uno di questi significa rompere un laboratorio. Verificati leggendo i
due repo.

1. Le env var `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` — nomi
   invariati. In Kubernetes arrivano da `envFrom`, quindi una rinomina è
   invisibile fino al runtime.
2. Servizi compose `app` e `popola-db`; `${HOST_IP}`; `docker-compose.yml` nella
   radice (il ruolo Ansible elenca i servizi e punta `project_src` alla radice).
3. Layout nell'immagine: `/app/popola_db/popola_db.py` con `data_piatti.py`
   accanto, `WORKDIR /app`, import `from src.database import …` con `PYTHONPATH=/app`.
4. Porta 8000, bind `0.0.0.0`, avvio via `CMD ["python3","main.py"]`.
5. `static/piatti.html` deve rispondere 200: è l'healthcheck di HAProxy
   (`LB_CHECK_PATH`).
6. `GET /menu/elenco-piatti` è la smoke test documentata in entrambi i lab.
7. `ARG GIT_SHA` + `LABEL org.opencontainers.image.revision` nel Dockerfile.
8. Nessuna env var **obbligatoria** nuova: solo facoltative con default.
9. **Nessun modulo nuovo nella radice.** Il Dockerfile elenca i file uno per
   uno; solo `src/` entra tutto. Un modulo nella radice supera il build e
   fallisce all'avvio con `ModuleNotFoundError`.

## Architettura

FastAPI + SQLAlchemy (ORM) + MySQL, frontend HTML/JS vanilla servito dalla stessa
applicazione. Nessun template engine, nessun build step per il frontend.

**Frontend:** quattro pagine (`index.html` generatore, `piatti.html` archivio
con le ricette, `storico.html` menu salvati, `ingredienti.html` catalogo) e il codice condiviso in `static/comune.js` +
`static/comune.css` (script normale, non modulo ES: le funzioni sono globali).
Finestre: `<dialog class="finestra">` con `testataFinestra()` (X fissa in
alto) e il contenuto in `.corpo-finestra`. Date: `htmlCampoData()` +
`preparaCampoData()`, testo gg/mm/aaaa davanti a un `<input type="date">`
invisibile che tiene il valore ISO (chi legge la data usa quello).
Ogni valore dal database che finisce in `innerHTML` passa da `escapeHtml()`;
le date si calcolano in ora locale, mai con `toISOString()`. Sotto i 700px
(`VISTA_COMPATTA`) la settimana si disegna con i giorni sulle righe. I file
statici escono con `Cache-Control: no-cache` ([src/statici.py](src/statici.py)):
senza, dopo un rilascio i browser tengono per giorni le pagine vecchie.

**Flusso di generazione:** `static/index.html` → `POST /menu` →
[router.py](src/router.py) valida il body come `Richiesta` → [service.py](src/service.py)
`genera_menu_ordinato(db, richiesta)` → `Risposta` → il frontend può inviarlo a
`POST /menu/salva`. Lo storico (`/menu/settimane`, `/menu/settimane/{data}`)
restituisce la **stessa forma** `Risposta`, così il frontend la disegna e la
risalva con lo stesso codice.

**Sessioni del database.** Gli endpoint ricevono la sessione con
`Depends(get_db)` ([src/database.py](src/database.py)) e i service la ricevono
come parametro. **Chi apre chiude**: né gli endpoint né i service devono
chiamare `db.close()`. È anche ciò che rende possibile
`app.dependency_overrides[get_db]` nei test.

**Configurazione in un punto solo:** [src/config.py](src/config.py), importato
sia dall'app sia da `popola_db.py`. Sta in `src/` per il vincolo 9. Stampa una
diagnostica all'avvio che dice, per ogni variabile, se il valore viene
dall'ambiente o da un default, con la password mascherata.

**Due livelli di modelli, da tenere allineati a mano:**
- ORM in [src/database.py](src/database.py): `PiattoDB`, `MacroDB`,
  `SettimanaDB`, `PastoSalvatoDB`, `IngredienteDB`, `IngredientePiattoDB`,
  `IngredientePastoDB`, `ListaSpesaDB`, `VoceListaDB`
- Pydantic in [src/piatto.py](src/piatto.py) (`PiattoBase` → `Piatto` con id,
  `PiattoNelMenu` = `Piatto` + `ruolo` + `ingredienti` dei pasti a mano,
  `PiattoCreate` senza id, con nome non vuoto, tempo ≥ 0 e `ingredienti`
  facoltativi), [src/ingredienti.py](src/ingredienti.py) (`RigaIngrediente`,
  `Ricetta`, `ListaSpesa`), [src/richiesta_menu.py](src/richiesta_menu.py),
  [src/risposta_menu.py](src/risposta_menu.py) (`Risposta` con `persone` e
  `presenze`)

⚠️ **Aggiungere una colonna a un modello ORM è la modifica più pericolosa del
repo.** `Base.metadata.create_all()` non esegue `ALTER TABLE` e i due lab hanno
volumi persistenti: la colonna non comparirebbe e ogni query fallirebbe con
`Unknown column`. L'app partirebbe comunque (l'engine è lazy) e HAProxy
resterebbe verde perché controlla un file statico. Serve una migrazione esplicita.

**Due modi di creare il database, da tenere allineati:**
- `popola_db.py` (compose, lab): `create_all` + `sincronizza()`, che allinea i
  dati al dataset e **cancella** i piatti assenti, compresi quelli aggiunti
  dall'interfaccia;
- `python3 -m src.migrazioni` (cluster homelab): Alembic,
  [src/migrations/versions/](src/migrations/versions/). La `0001` crea solo le
  tabelle mancanti, la `0002` inserisce solo i piatti mancanti per
  `(nome, proteina)`, la `0003` e la `0004` aggiungono
  `pasti_salvati.proteina_manuale` e `pasti_salvati.ruolo` solo se mancano,
  la `0005` crea ingredienti, ricette e lista e le colonne `persone`,
  la `0006` (solo dati) corregge due piatti, ne aggiunge 7 e inserisce le
  ricette dei piatti che non ne hanno una: **adottano** anche un database
  creato da `popola_db.py`.

**Ricette del dataset:** la fonte e' [bozze_ricette/ricette.py](bozze_ricette/ricette.py),
un foglio di lavoro (non entra nell'immagine) con le kcal di ogni ingrediente
e un tetto calorico per proteina: eseguito, dice per ogni piatto se la parte
proteica lo supera. La `0006` ne contiene una **copia congelata**: cambiare la
bozza dopo il rilascio richiede una revisione nuova. Quantita' per una persona
(media delle porzioni dei due utenti); regole: prima le calorie (il tetto e'
un massimo), poi piu' proteine che grassi, poi ingredienti poco lavorati.
`popola_db.py` le ricette **non** le inserisce.

⚠️ `popola_db.py` non aggiunge colonne a un database esistente: i lab che
aggiornano l'immagine devono applicare la `0003`/`0004`/`0005` (vedi `NOTE_LAB.md`,
punto 8).

Ogni modifica a un modello ORM richiede una **nuova revisione** in
`src/migrations/versions/`: `test_lo_schema_delle_migrazioni_coincide_con_i_modelli_orm`
fallisce se schema e modelli divergono. Le revisioni già scritte non si
modificano, e non importano né i modelli né `data_piatti.py` (sono fotografie).
Nel cluster il codice vecchio gira per qualche secondo sullo schema nuovo:
ogni migrazione deve essere compatibile con la versione precedente.

**Gli enum non arrivano al database.** [src/enums.py](src/enums.py) definisce
`Proteina`, `Stagione`, `Tipologia`, `Giorni_settimana`, ma le colonne sono
`String` e i confronti sono sui **valori stringa**. `valore_enum()` in
`src/enums.py` è l'unico punto che estrae `.value`. Modificare un `value`
rompe silenziosamente il matching finché i record non vengono riscritti.

**Chiavi dei pasti.** Il servizio indicizza la settimana con
`f"{giorno}_{momento}"`, dove `giorno` è **senza** accento (`lunedi`) mentre
`Giorni_settimana` li usa **con** l'accento (`lunedì`). `service.py` normalizza
con `.replace("ì", "i")`. Rispettare entrambe le convenzioni.

**Algoritmo di generazione** (`genera_menu_ordinato`), 14 slot. La settimana
parte dal giorno di `data_inizio_settimana` (`giorni_dal()` ruota l'ordine) e
ogni passaggio segue l'ordine reale. Pietanze (`_scegli_pietanze`):
1. legge da `macro` le frequenze per proteina e le decrementa in base alle
   pietanze bloccate (i contorni bloccati non contano);
2. costruisce un pool di proteine lungo quanto i posti liberi;
3. riempie **a ritroso** i pranzi dei giorni lavorativi filtrando per
   proteina, stagione (`stagione_compatibile`: solo le stagioni scelte,
   `generico` compreso; NULL = generico), `tempo <= tempo_massimo` e
   `adatto_al_lavoro`, escludendo i contorni; con probabilità 0.60 ripete il
   piatto nel giorno precedente (avanzi — il verso all'indietro serve perché
   l'avanzo si cucina *prima* di essere consumato) e registra la coppia;
4. riempie gli slot restanti; se nessun candidato passa i filtri inserisce un
   segnaposto con **`id=999`** e nome `"Manca <proteina>"`.

Contorni, dopo le pietanze: li ricevono primi e secondi (`vuole_contorno`),
tranne gli slot con un contorno bloccato o in `Richiesta.senza_contorno`.
`abbina_contorni()` (pura) li raggruppa a coppie — prima gli avanzi, poi lo
slot dopo, poi due slot dopo; mai più di due — e `scegli_contorni()` dà a
ogni coppia un contorno diverso. I contorni **ignorano la stagione** e il
tempo massimo vale per il contorno da solo. Nella risposta ogni pasto è
`[pietanza, contorno?]` di `PiattoNelMenu` con il campo `ruolo`.

`id=999` è un valore sentinella: `salva_menu_settimanale()` lo salva come
`nome_manuale` + `proteina_manuale` con `piatto_id=None`, e lo storico lo
rilegge come segnaposto. Vale per i "Manca …", i pasti scritti a mano e i
piatti staccati. Ogni codice che manipola i piatti deve gestirlo.

**Sonde:** `/health/live` (non tocca il DB) e `/health/ready` (`SELECT 1`, 503 se
fallisce), registrate in [src/health.py](src/health.py). In
[main.py](main.py) l'ordine è vincolante: `include_router` **prima** di
`app.mount("/")`, altrimenti `StaticFiles` intercetta tutto e risponde 404 senza
alcun errore in avvio.

**Persistenza:** salvare una settimana già presente **cancella e riscrive** i
suoi `pasti_salvati` (upsert per `data_inizio`). Una riga per piatto, con
`ruolo` (NULL = pietanza: righe scritte prima della 0004) e `persone` (NULL =
come la settimana). Salvare **rigenera la lista della spesa** nello stesso
commit. L'elenco dello storico conta gli **slot** distinti, non le righe.

**Distacco:** prima di modificare o eliminare un piatto,
`_stacca_dai_menu_salvati()` converte i pasti che lo usano in copie fuori
archivio (`piatto_id=NULL`, nome e proteina copiati). Lo storico resta com'era
e la foreign key `pasti_salvati.piatto_id` (senza `ON DELETE`) non scatta:
eliminare un piatto usato **non** risponde più 409. Una modifica che non
cambia nessun campo non stacca nulla. Il distacco **copia anche la ricetta**
in `pasto_ingredienti` (prima di sostituire quella del piatto); cambiare solo
la ricetta non stacca.

**Ricette e lista della spesa:** catalogo unico `ingredienti` (una sola unità
fra `g`/`ml`/`pz`, flag dispensa); quantità **per una persona**. La logica sta
in [src/ricette.py](src/ricette.py) (catalogo, scrittura e lettura delle
ricette, nessun commit: scrive nella transazione di chi chiama) e in
[src/lista_spesa.py](src/lista_spesa.py): `componi_lista()` è **pura** (somma
per nome normalizzato + unità, × persone del pasto, dispensa senza quantità,
piatti senza ricetta come voci uniche) e va testata senza database. La lista
salvata è una **fotografia** (testo e numeri copiati): leggerla non ricalcola.
Nessuna `relationship` dal genitore verso le righe di ricetta: con una
relationship caricata l'ORM, al delete del genitore, metterebbe a NULL la
foreign key invece di lasciar lavorare l'`ON DELETE CASCADE`, su cui conta
`popola_db.py`. `GIORNI`, `MOMENTI`, `ID_SEGNAPOSTO` stanno in
[src/costanti.py](src/costanti.py) per evitare un import circolare
service ↔ lista_spesa.

## Vincoli operativi

- `docker-compose.yml` **non definisce un servizio MySQL**: `DB_HOST=db`
  presuppone un database esterno raggiungibile su quella rete.
- Il `.env` serve a **due cose distinte**: Compose lo legge da solo per
  interpolare `${HOST_IP}` nel compose file, e `env_file:` lo inietta nel
  container. Se `HOST_IP` manca, Compose emette solo un warning e la porta
  finisce esposta su tutte le interfacce.
- `popola_db.py` **svuota `pasti_salvati` a ogni esecuzione** (default). Non è
  un capriccio: `PastoSalvatoDB.piatto_id` è una FK senza `ON DELETE`, quindi è
  lo svuotamento a rendere possibile la rimozione dei piatti obsoleti.
  Disattivabile con `POPOLA_DB_SVUOTA_STORICO=false`, al prezzo di non poter
  più rimuovere un piatto già usato in un menù.
- `popola_db.py` esce con **codice 1** se il popolamento fallisce. La riga di
  log `Sincronizzazione database completata.` è un contratto: la procedura di
  verifica del lab Kubernetes la cerca testualmente.
- L'app **non crea mai le tabelle**: `init_db()` esiste ma non è chiamato da
  nessuno. Le crea `popola_db.py` (`create_all`) oppure `src.migrazioni`. È corretto (due repliche che
  fanno DDL in parallelo sono una pessima idea), ma è una dipendenza d'ordine.
- CORS è `allow_origins=["*"]` — da restringere prima di qualsiasi esposizione reale.
- Le label OCI stanno **in fondo** al Dockerfile di proposito: `revision` cambia
  a ogni commit e invaliderebbe i layer di `apk add`/`pip install`.
- `requirements.txt` fissa con `==` tutte le versioni, anche le indirette:
  per aggiornarle seguire la procedura in testa al file (build senza cache,
  verifiche, `pip freeze` dall'immagine). L'immagine non ha `USER`: nel
  cluster gira come uid 1000 con root filesystem in sola lettura, imposto dal
  chart (verificato con `docker run --read-only --cap-drop ALL --user 1000:1000`).

## Test

`tests/conftest.py` usa SQLite in memoria. Tre dettagli sono documentati lì e
non vanno rimossi: `StaticPool` (il database in memoria vive nella singola
connessione), `check_same_thread=False` (`TestClient` gira in un altro thread) e
`PRAGMA foreign_keys=ON` (SQLite **non** applica le FK di default — senza, il
test sull'eliminazione di un piatto referenziato passerebbe in verde anche con
il bug presente).

Cosa SQLite non cattura: `VARCHAR` troppo corti, differenze di collation, e
soprattutto gli errori `Unknown column`. La smoke test sullo stack reale resta
indispensabile.

## Configurazione

| Variabile | Default | Note |
|---|---|---|
| `DB_HOST` | `db` | |
| `DB_PORT` | `3306` | |
| `DB_NAME` | `menu_progetto` | in Kubernetes è `menu`, in Ansible `progetto` |
| `DB_USER` | `menu` | |
| `DB_PASSWORD` | `menu` | |
| `DB_STRICT` | `false` | se `true`, un default diventa `sys.exit(1)` |
| `DB_RETRY_TENTATIVI` | `30` | tentativi di connessione di `popola_db.py` e `src.migrazioni` |
| `DB_RETRY_ATTESA` | `5` | secondi fra i tentativi |
| `POPOLA_DB_SVUOTA_STORICO` | `true` | se `false`, conserva i menù salvati |
| `POPOLA_DB_ABILITATO` | `true` | se `false`, `popola_db.py` esce con 0 senza collegarsi (per chi usa le migrazioni) |
| `HOST_IP` | — | usato **solo** da Compose per il binding della porta |

I default **non corrispondono a nessuno dei due lab** e sono sbagliati in modo
plausibile: vanno sempre sovrascritti. La diagnostica all'avvio esiste per
rendere visibile il fallback.

## Deploy

Due destinazioni, indipendenti:
- **laboratorio** `kubernetes-lab`: manifest scritti a mano, immagine `:v2`
  (https://github.com/MartinaZelli/kubernetes-lab, cartella `manifests/`);
- **cluster homelab** (Flux): chart Helm in [deploy/chart/](deploy/chart/),
  basato sulla libreria bjw-s `common`. Il repo homelab installa
  `oci://ghcr.io/martinazelli/charts/menu` a una versione fissata.

Immagine e chart si pubblicano **solo** pubblicando una GitHub release
`vX.Y.Z` ([.github/workflows/publish.yml](.github/workflows/publish.yml)): test,
build amd64, push di `ghcr.io/martinazelli/menu:X.Y.Z` e del chart `X.Y.Z`.
`version` e `appVersion` in `Chart.yaml` restano `0.0.0`: li imposta il
workflow. Il chart si aspetta un Secret `menu-secrets` (chiavi `root-password`,
`db-password`) creato dal cluster.

## Convenzioni

Codice, identificatori, commenti e messaggi di commit sono in **italiano**.
Mantieni questa lingua. I commenti spiegano il **perché**, non il cosa: le
scelte non ovvie (l'ordine dei mount, `def` invece di `async def`, il legame fra
svuotamento e foreign key) sono annotate sul posto di proposito.
