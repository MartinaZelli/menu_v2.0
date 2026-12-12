#!/usr/bin/env bash
# Verifica un'immagine frontend: la avvia con le restrizioni del cluster
# (filesystem in sola lettura, nessuna capability, uid 101) e controlla
# le risposte HTTP che il resto dell'infrastruttura si aspetta.
set -euo pipefail

readonly TENTATIVI=30
readonly ATTESA=1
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
    exit 1
}

docker run -d --name "$NOME" --read-only --tmpfs /tmp --cap-drop ALL \
    --user "$UID_GID" -p "127.0.0.1::$PORTA_CONTENITORE" "$IMMAGINE" > /dev/null

porta=$(docker port "$NOME" "$PORTA_CONTENITORE/tcp" | head -n 1 | sed 's/.*://')
readonly BASE="http://127.0.0.1:$porta"

pronto=no
for _ in $(seq "$TENTATIVI"); do
    if curl -fsS -o /dev/null "$BASE/index.html" 2> /dev/null; then
        pronto=si
        break
    fi
    sleep "$ATTESA"
done
if [ "$pronto" != si ]; then
    docker logs "$NOME" >&2 || true
    fallisci "/index.html non risponde dopo $TENTATIVI tentativi"
fi

codice() {
    curl -s -o /dev/null -w '%{http_code}' "$@"
}

for percorso in index.html piatti.html storico.html ingredienti.html comune.js comune.css; do
    ottenuto=$(codice "$BASE/$percorso")
    [ "$ottenuto" = 200 ] || fallisci "/$percorso risponde $ottenuto, atteso 200"
done

intestazioni=$(curl -s -D - -o /dev/null "$BASE/index.html")
cache=$(echo "$intestazioni" | grep -i '^cache-control:' | sed 's/^[^:]*: *//' | tr -d '\r' || true)
[ "$cache" = "$CACHE_ATTESA" ] || fallisci "Cache-Control di /index.html e' '$cache', atteso '$CACHE_ATTESA'"

etag=$(echo "$intestazioni" | grep -i '^etag:' | sed 's/^[^:]*: *//' | tr -d '\r' || true)
[ -n "$etag" ] || fallisci "ETag assente su /index.html"

intestazioni304=$(curl -s -D - -o /dev/null -H "If-None-Match: $etag" "$BASE/index.html")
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
