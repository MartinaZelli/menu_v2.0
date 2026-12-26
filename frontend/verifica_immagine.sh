#!/usr/bin/env bash
# Verifica un'immagine frontend: la avvia con le restrizioni del cluster
# (filesystem in sola lettura, nessuna capability, uid 101) e controlla
# le risposte HTTP che il resto dell'infrastruttura si aspetta.
set -euo pipefail

readonly TENTATIVI=30
readonly ATTESA=1
# Secondi concessi a ogni risposta: senza un limite curl aspetterebbe per sempre
# un server che accetta la connessione e non risponde.
readonly MAX_RISPOSTA=5
readonly UID_GID="101:101"
readonly PORTA_CONTENITORE=8080
readonly CACHE_ATTESA="no-cache"

if [ $# -ne 1 ]; then
    echo "Uso: $0 <immagine>" >&2
    exit 2
fi
readonly IMMAGINE="$1"
readonly NOME="verifica-frontend-$$"

pulizia() {
    docker rm -f "$NOME" > /dev/null 2>&1 || true
}
trap pulizia EXIT

fallisci() {
    echo "ERRORE: $1" >&2
    echo "--- log di $NOME" >&2
    docker logs --tail 40 "$NOME" >&2 || true
    exit 1
}

docker run -d --name "$NOME" --read-only --tmpfs /tmp --cap-drop ALL \
    --user "$UID_GID" -p "127.0.0.1::$PORTA_CONTENITORE" "$IMMAGINE" > /dev/null

# Senza "|| fallisci", con set -e lo script si chiuderebbe qui se nginx e' gia'
# terminato, e la pulizia cancellerebbe i log che spiegano il perche'.
porta=$(docker port "$NOME" "$PORTA_CONTENITORE/tcp" | head -n 1 | sed 's/.*://') \
    || fallisci "il contenitore non e' in esecuzione"
readonly BASE="http://127.0.0.1:$porta"

pronto=no
for _ in $(seq "$TENTATIVI"); do
    if curl --max-time "$MAX_RISPOSTA" -fsS -o /dev/null "$BASE/index.html" 2> /dev/null; then
        pronto=si
        break
    fi
    sleep "$ATTESA"
done
[ "$pronto" = si ] || fallisci "/index.html non risponde dopo $TENTATIVI tentativi"

# Se curl fallisce, il suo codice di uscita si aggiunge a quello HTTP e il
# confronto che segue chiama fallisci: con il corpo bloccato dopo le intestazioni,
# %{http_code} da solo vale 200. Le chiamate con -D - piu' sotto guardano solo le
# intestazioni e tengono || true: se non arrivano, restano vuote.
codice() {
    curl --max-time "$MAX_RISPOSTA" -s -o /dev/null -w '%{http_code}' "$@" || echo " (curl: $?)"
}

for percorso in index.html piatti.html storico.html ingredienti.html comune.js comune.css; do
    ottenuto=$(codice "$BASE/$percorso")
    [ "$ottenuto" = 200 ] || fallisci "/$percorso risponde $ottenuto, atteso 200"
done

# Con fetch() diretto una pagina salterebbe la gestione della fine sessione,
# che sta in chiamaServer() di comune.js.
for percorso in index.html piatti.html storico.html ingredienti.html; do
    pagina=$(curl --max-time "$MAX_RISPOSTA" -fsS "$BASE/$percorso") || fallisci "/$percorso non si scarica"
    if grep -nE '(^|[^[:alnum:]_])fetch\(' <<< "$pagina"; then
        fallisci "/$percorso chiama fetch() invece di chiamaServer()"
    fi
done

intestazioni=$(curl --max-time "$MAX_RISPOSTA" -s -D - -o /dev/null "$BASE/index.html" || true)
cache=$(echo "$intestazioni" | grep -i '^cache-control:' | sed 's/^[^:]*: *//' | tr -d '\r' || true)
[ "$cache" = "$CACHE_ATTESA" ] || fallisci "Cache-Control di /index.html e' '$cache', atteso '$CACHE_ATTESA'"

etag=$(echo "$intestazioni" | grep -i '^etag:' | sed 's/^[^:]*: *//' | tr -d '\r' || true)
[ -n "$etag" ] || fallisci "ETag assente su /index.html"

intestazioni304=$(curl --max-time "$MAX_RISPOSTA" -s -D - -o /dev/null -H "If-None-Match: $etag" "$BASE/index.html" || true)
stato304=$(echo "$intestazioni304" | head -n 1 | awk '{print $2}')
[ "$stato304" = 304 ] || fallisci "If-None-Match risponde $stato304, atteso 304"
cache304=$(echo "$intestazioni304" | grep -i '^cache-control:' | sed 's/^[^:]*: *//' | tr -d '\r' || true)
[ "$cache304" = "$CACHE_ATTESA" ] || fallisci "Cache-Control del 304 e' '$cache304', atteso '$CACHE_ATTESA'"

for percorso in menu/elenco-piatti 50x.html; do
    ottenuto=$(codice "$BASE/$percorso")
    [ "$ottenuto" = 404 ] || fallisci "/$percorso risponde $ottenuto, atteso 404"
done

if docker logs "$NOME" 2>&1 | grep -E '\[emerg\]|\[crit\]|Read-only file system'; then
    fallisci "i log del contenitore contengono errori"
fi

echo "OK: $IMMAGINE verificata"
