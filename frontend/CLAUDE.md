# Frontend

Pagine HTML/JS vanilla in [static/](static/), servite da nginx non privilegiato. Nessun template engine, nessun build step, nessuna dipendenza npm. Le regole operative di quest'area sono in `.claude/rules/frontend.md` e si caricano da sole.

## Pagine

Quattro pagine e il codice condiviso:

- `index.html`: generatore. `index.html?settimana=AAAA-MM-GG` apre un menù salvato; con `&data=AAAA-MM-GG` lo sposta su un'altra data e salvandolo se ne crea una copia.
- `piatti.html`: archivio dei piatti, con le ricette.
- `storico.html`: menù salvati.
- `ingredienti.html`: catalogo degli ingredienti.
- `comune.js` + `comune.css`: script normale, **non** modulo ES: le funzioni sono globali.

Finestre: `<dialog class="finestra">` con `testataFinestra()` (X fissa in alto) e il contenuto in `.corpo-finestra`. Date: `htmlCampoData()` + `preparaCampoData()`, testo gg/mm/aaaa davanti a un `<input type="date">` invisibile che tiene il valore ISO (chi legge la data usa quello). Sotto i 700px (`VISTA_COMPATTA`) la settimana si disegna con i giorni sulle righe.

## API

Il frontend chiama il backend con percorsi relativi (`chiamaServer("/menu/...")`): le due applicazioni condividono l'host e la divisione per percorso la fanno l'Ingress del chart, il proxy di compose e HAProxy nel lab. Le risposte di storico e generatore hanno la stessa forma (`Risposta`), quindi la stessa funzione le disegna e le risalva. Il riferimento delle API è su `/docs/scalar`.

`chiamaServer()` (in `comune.js`) è `fetch` più la fine della sessione del proxy di login: su un 401 chiede `/oauth2/auth` e, se risponde 401, salva in `sessionStorage` ciò che non è salvato e ricarica la pagina (una volta, non più di una ogni 10 secondi). Senza proxy il 401 arriva a chi ha chiamato. Un editor registra i suoi valori con `registraBozza(nome, leggi)` e, a dati caricati, li riprende con `riprendiBozza(nome)` e poi cancella la bozza con `chiudiBozza(nome)`: se il caricamento fallisce la bozza resta per il successivo. Nulla viene inviato da solo. Con la scheda nascosta si aspetta che torni in vista prima di chiedere `/oauth2/auth`.

Il proxy di login deve quindi rispondere 401, e non con il redirect, sui percorsi delle API (oauth2-proxy: `api-route: ^/menu(/|$)`; le pagine statiche non stanno sotto `/menu`) e servire `/oauth2/auth` sullo stesso host.

## Immagine

- [Dockerfile](Dockerfile): `nginx/nginx-unprivileged` (alpine slim), uid/gid 101, porta 8080. I file di default dell'immagine (`index.html`, `50x.html`) vengono rimossi.
- [nginx.conf](nginx.conf): `Cache-Control: no-cache` su ogni risposta (anche 304) ed ETag. Senza, dopo un rilascio i browser tengono per giorni le pagine vecchie (freschezza euristica, RFC 9111 §4.2.2); `no-cache` non vieta la cache, impone la riconvalida, che costa un 304. Percorsi sconosciuti → 404, nessun fallback su `index.html`: non c'è un router lato client, e un 200 su `/menu/...` nasconderebbe un errore di instradamento a monte.
- Deve girare con root filesystem in sola lettura, tutte le capability tolte e `/tmp` scrivibile (tmpfs o emptyDir): nginx ci scrive pid e file temporanei.
- [verifica_immagine.sh](verifica_immagine.sh) `<immagine>`: avvia l'immagine con quelle restrizioni e controlla pagine, intestazioni di cache, 304, 404 e log. Gira in CI su ogni PR, su ogni push a `main` e prima della pubblicazione; va aggiornata se si aggiunge una pagina.
