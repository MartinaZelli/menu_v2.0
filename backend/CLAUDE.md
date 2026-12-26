# Backend

FastAPI + SQLAlchemy (ORM) + MySQL. Serve solo le API: le pagine stanno in `frontend/` e in un'immagine separata. I comandi sono nel [CLAUDE.md della radice](../CLAUDE.md) e si lanciano da questa cartella. Le regole operative di quest'area sono in `.claude/rules/` (backend, migrazioni, test, immagini) e si caricano da sole.

## Rotte

- `/menu/*`: le API ([src/router.py](src/router.py)). `GET /menu/elenco-piatti` è la smoke test dei laboratori.
- `/docs` (Swagger), `/docs/scalar` (Scalar, [src/documentazione.py](src/documentazione.py)), `/openapi.json`. ReDoc è spento: `/redoc` non sarebbe instradato.
- `/health/live` (non tocca il DB) e `/health/ready` (`SELECT 1`, 503 se fallisce), in [src/health.py](src/health.py). Dichiarate `def` e non `async def`: un `SELECT 1` bloccante in una funzione async fermerebbe l'event loop, e con lui anche `/health/live`.

Solo `/menu`, `/docs` e `/openapi.json` arrivano al backend da fuori. Una rotta nuova va messa sotto uno di questi prefissi, altrimenti Ingress e proxy la mandano al frontend (404).

## Flusso di generazione

`POST /menu` → [router.py](src/router.py) valida il body come `Richiesta` → [service.py](src/service.py) `genera_menu_ordinato(db, richiesta)` → `Risposta` → il frontend può inviarlo a `POST /menu/salva`. Lo storico (`/menu/settimane`, `/menu/settimane/{data}`) restituisce la **stessa forma** `Risposta`, così il frontend la disegna e la risalva con lo stesso codice.

## Sessioni del database

Gli endpoint ricevono la sessione con `Depends(get_db)` ([src/database.py](src/database.py)) e i service la ricevono come parametro. **Chi apre chiude**: né gli endpoint né i service chiamano `db.close()`. È anche ciò che rende possibile `app.dependency_overrides[get_db]` nei test.

## Configurazione

In un punto solo: [src/config.py](src/config.py), importato sia dall'app sia da `popola_db.py`. Stampa una diagnostica all'avvio che dice, per ogni variabile, se il valore viene dall'ambiente o da un default, con la password mascherata.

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
| `HOST_IP` | — | usato **solo** da Compose per il binding della porta del proxy |

I default **non corrispondono a nessun laboratorio** e sono sbagliati in modo plausibile: vanno sempre sovrascritti. La diagnostica all'avvio esiste per rendere visibile il fallback.

## Modelli, su due livelli da tenere allineati a mano

- ORM in [src/database.py](src/database.py): `PiattoDB`, `MacroDB`, `SettimanaDB`, `PastoSalvatoDB`, `IngredienteDB`, `IngredientePiattoDB`, `IngredientePastoDB`, `ListaSpesaDB`, `VoceListaDB`.
- Pydantic in [src/piatto.py](src/piatto.py) (`PiattoBase` → `Piatto` con id, `PiattoNelMenu` = `Piatto` + `ruolo` + `ingredienti` dei pasti a mano, `PiattoCreate` senza id, con nome non vuoto, tempo ≥ 0 e `ingredienti` facoltativi), [src/ingredienti.py](src/ingredienti.py) (`RigaIngrediente`, `Ricetta`, `ListaSpesa`), [src/richiesta_menu.py](src/richiesta_menu.py), [src/risposta_menu.py](src/risposta_menu.py) (`Risposta` con `persone` e `presenze`).

## Due modi di creare il database

- `popola_db.py` (compose, laboratori): `create_all` + `sincronizza()`, che allinea i dati al dataset e **cancella** i piatti assenti, compresi quelli aggiunti dall'interfaccia. `popola_db.py` non aggiunge colonne a un database esistente.
- `python3 -m src.migrazioni` (cluster homelab, proposto per il lab Ansible nella issue iac-homelab-opentofu-ansible#1): Alembic, [src/migrations/versions/](src/migrations/versions/). La `0001` crea solo le tabelle mancanti, la `0002` inserisce solo i piatti mancanti per `(nome, proteina)`, la `0003` e la `0004` aggiungono `pasti_salvati.proteina_manuale` e `pasti_salvati.ruolo` solo se mancano, la `0005` crea ingredienti, ricette e lista e le colonne `persone`, la `0006` (solo dati) corregge due piatti, ne aggiunge 7 e inserisce le ricette dei piatti che non ne hanno una, la `0007` aggiunge `piatti.vuole_contorno` e mette "no" a 47 piatti, solo dove è NULL. Insieme **adottano** anche un database creato da `popola_db.py`.

L'app **non crea mai le tabelle**: `init_db()` esiste ma non è chiamato da nessuno. È corretto (due repliche che fanno DDL in parallelo sono una pessima idea), ma è una dipendenza d'ordine.

## Ricette del dataset

La fonte è [bozze_ricette/ricette.py](bozze_ricette/ricette.py), un foglio di lavoro (non entra nell'immagine) con le kcal di ogni ingrediente e un tetto calorico per proteina: eseguito, dice per ogni piatto se la parte proteica lo supera. La `0006` ne contiene una **copia congelata**. Quantità per una persona (media delle porzioni dei due utenti); regole: prima le calorie (il tetto è un massimo), poi più proteine che grassi, poi ingredienti poco lavorati. `popola_db.py` le ricette **non** le inserisce.

## Algoritmo di generazione

`genera_menu_ordinato`, 14 slot. La settimana parte dal giorno di `data_inizio_settimana` (`giorni_dal()` ruota l'ordine) e ogni passaggio segue l'ordine reale. Pietanze (`_scegli_pietanze`):

1. legge da `macro` le frequenze per proteina e le decrementa in base alle pietanze bloccate (i contorni bloccati non contano);
2. costruisce un pool di proteine lungo quanto i posti liberi, completandolo solo con quelle a frequenza > 0;
3. riempie **a ritroso** i pranzi dei giorni lavorativi filtrando per proteina, stagione (`stagione_compatibile`: solo le stagioni scelte, `generico` compreso; NULL = generico), `tempo <= tempo_massimo` e `adatto_al_lavoro`, escludendo i contorni; con probabilità 0.60 ripete il piatto nel giorno precedente (avanzi: il verso all'indietro serve perché l'avanzo si cucina *prima* di essere consumato) e registra la coppia;
4. riempie gli slot restanti. In 3 e 4 `SceltaPietanze.scegli()` estrae solo fra le proteine del pool con un piatto adatto, preferisce i nomi non ancora usati (bloccati compresi) e ripiega sulle altre proteine con frequenza > 0 solo se quelle del pool non hanno piatti adatti, nemmeno già usati (la frequenza prevale sulla varietà); se nessuna ha un candidato inserisce un segnaposto con **`id=999`** e nome `"Manca <proteina>"`.

Contorni, dopo le pietanze: li ricevono primi e secondi (`vuole_contorno`) che non hanno `piatti.vuole_contorno` a `False` (NULL = sì; sulle pietanze bloccate d'archivio vale il database, non il client), tranne gli slot con un contorno bloccato o in `Richiesta.senza_contorno`. `abbina_contorni()` (pura) li raggruppa a coppie (prima gli avanzi, poi lo slot dopo, poi due slot dopo; mai più di due) e `scegli_contorni()` dà a ogni coppia un contorno diverso. I contorni **ignorano la stagione** e il tempo massimo vale per il contorno da solo. Nella risposta ogni pasto è `[pietanza, contorno?]` di `PiattoNelMenu` con il campo `ruolo`.

## Persistenza, distacco, ricette

- **Salvataggio**: salvare una settimana già presente **cancella e riscrive** i suoi `pasti_salvati` (upsert per `data_inizio`). Una riga per piatto, con `ruolo` (NULL = pietanza: righe scritte prima della 0004) e `persone` (NULL = come la settimana). Salvare **rigenera la lista della spesa** nello stesso commit. L'elenco dello storico conta gli **slot** distinti, non le righe.
- **Distacco**: prima di modificare o eliminare un piatto, `_stacca_dai_menu_salvati()` converte i pasti che lo usano in copie fuori archivio (`piatto_id=NULL`, nome e proteina copiati). Lo storico resta com'era e la foreign key `pasti_salvati.piatto_id` (senza `ON DELETE`) non scatta: eliminare un piatto usato **non** risponde 409. Una modifica che non cambia nessun campo non stacca nulla. Il distacco **copia anche la ricetta** in `pasto_ingredienti` (prima di sostituire quella del piatto); cambiare solo la ricetta non stacca.
- **Ricette e lista della spesa**: catalogo unico `ingredienti` (una sola unità fra `g`/`ml`/`pz`, flag dispensa); quantità **per una persona**. La logica sta in [src/ricette.py](src/ricette.py) (catalogo, scrittura e lettura delle ricette, nessun commit: scrive nella transazione di chi chiama) e in [src/lista_spesa.py](src/lista_spesa.py): `componi_lista()` è **pura** (somma per nome normalizzato + unità, × persone del pasto, dispensa senza quantità, piatti senza ricetta come voci uniche). La lista salvata è una **fotografia** (testo e numeri copiati): leggerla non ricalcola. `GIORNI`, `MOMENTI`, `ID_SEGNAPOSTO` stanno in [src/costanti.py](src/costanti.py) per evitare un import circolare service ↔ lista_spesa.

## `popola_db.py`

- **Svuota `pasti_salvati` a ogni esecuzione** (default): `PastoSalvatoDB.piatto_id` è una FK senza `ON DELETE`, ed è lo svuotamento a rendere possibile la rimozione dei piatti obsoleti. Disattivabile con `POPOLA_DB_SVUOTA_STORICO=false`, al prezzo di non poter più rimuovere un piatto già usato in un menù.
- Esce con **codice 1** se il popolamento fallisce. La riga di log `Sincronizzazione database completata.` è un contratto: la procedura di verifica del lab Kubernetes la cerca testualmente.
- Nel container gira da `/app/popola_db/` con `PYTHONPATH=/app`.

## Immagine

[Dockerfile](Dockerfile): `python:3.12-alpine3.24`, file della radice elencati uno per uno, `src/` intero. L'immagine non ha `USER`: nel cluster gira come uid 1000 con root filesystem in sola lettura, imposto dal chart. [verifica_immagine.sh](verifica_immagine.sh) `<immagine>` la avvia con quelle restrizioni su un MySQL usa e getta (versione letta dal chart): migrazioni due volte, poi sonda e API. Gira in CI su ogni PR. Nessun CORS: pagine e API stanno sulla stessa origine (se servisse un client altrove, un elenco preciso di origini, mai `*`); l'API non ha autenticazione.
