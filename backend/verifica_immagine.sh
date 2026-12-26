#!/usr/bin/env bash
# Verifica un'immagine backend contro un MySQL vero, usa e getta: applica le
# migrazioni, le rilancia, avvia l'app e controlla le risposte HTTP. Tutto con
# le restrizioni del cluster (filesystem in sola lettura, nessuna capability,
# uid 1000).
# I test usano SQLite, che non vede gli errori tipici di MySQL: colonne
# mancanti, VARCHAR troppo corti, collation.
# Prima controlla che nell'immagine ci siano solo le dipendenze fissate in
# requirements.txt.
set -euo pipefail

readonly TENTATIVI=30
readonly ATTESA=1
# Secondi concessi a ogni risposta: senza un limite curl aspetterebbe per sempre
# un server che accetta la connessione e non risponde.
readonly MAX_RISPOSTA=5
readonly UID_GID="1000:1000"
readonly PORTA_CONTENITORE=8000
readonly PASSWORD="verifica"

if [ $# -ne 1 ]; then
    echo "Uso: $0 <immagine>" >&2
    exit 2
fi
readonly IMMAGINE="$1"
readonly NOME="verifica-backend-$$"
readonly NOME_DB="$NOME-db"
RADICE=$(cd "$(dirname "$0")/.." && pwd)
readonly VALORI="$RADICE/deploy/chart/values.yaml"
readonly REQUISITI="$RADICE/backend/requirements.txt"

pulizia() {
    # -v: toglie anche i volumi anonimi creati dall'immagine di MySQL.
    docker rm -f -v "$NOME" "$NOME_DB" > /dev/null 2>&1 || true
    docker network rm "$NOME" > /dev/null 2>&1 || true
}
trap pulizia EXIT

fallisci() {
    echo "ERRORE: $1" >&2
    for contenitore in "$NOME_DB" "$NOME"; do
        echo "--- log di $contenitore" >&2
        docker logs --tail 40 "$contenitore" >&2 || true
    done
    exit 1
}

# nome==versione, con il nome normalizzato (PEP 503): pip freeze usa la grafia
# del pacchetto, che puo' differire da quella scritta a mano.
normalizza() {
    sed 's/#.*//; s/[[:space:]]//g; /^$/d' \
        | awk -F '==' -v OFS='==' '{ $1 = tolower($1); gsub(/[-_.]+/, "-", $1); print }' \
        | LC_ALL=C sort
}

# Una dipendenza indiretta non fissata si installa lo stesso, all'ultima
# versione: senza questo confronto non se ne accorgerebbe nessuno.
verifica_dipendenze() {
    local installate differenze
    installate=$(docker run --rm "$IMMAGINE" pip freeze)
    if differenze=$(diff <(normalizza < "$REQUISITI") <(normalizza <<< "$installate")); then
        return 0
    fi
    echo "ERRORE: pip freeze dell'immagine e backend/requirements.txt non coincidono." >&2
    echo "Righe con '<': solo in requirements.txt. Righe con '>': solo nell'immagine." >&2
    echo "$differenze" | grep '^[<>]' >&2
    exit 1
}

verifica_dipendenze

# La versione di MySQL viene dal chart: la verifica usa sempre quella del
# cluster, senza una seconda copia da aggiornare.
versione=$(sed -n '/repository: mysql$/,/tag:/s/^ *tag: *//p' "$VALORI" | tr -d '"')
if [ -z "$versione" ]; then
    echo "ERRORE: versione di MySQL non trovata in $VALORI" >&2
    exit 1
fi
echo "Verifica di $IMMAGINE con mysql:$versione"

docker network create "$NOME" > /dev/null
docker run -d --name "$NOME_DB" --network "$NOME" --tmpfs /var/lib/mysql \
    -e MYSQL_ROOT_PASSWORD="$PASSWORD" -e MYSQL_DATABASE=menu \
    -e MYSQL_USER=menu -e MYSQL_PASSWORD="$PASSWORD" "mysql:$versione" > /dev/null

# DB_STRICT come nel chart: una variabile mancante e' un errore.
readonly OPZIONI=(--network "$NOME" --read-only --cap-drop ALL
    --security-opt no-new-privileges --user "$UID_GID"
    -e DB_HOST="$NOME_DB" -e DB_PORT=3306 -e DB_NAME=menu -e DB_USER=menu
    -e DB_PASSWORD="$PASSWORD" -e DB_STRICT=true -e DB_RETRY_ATTESA=2)

# Il comando aspetta da solo che MySQL sia pronto (src/attesa_db.py).
# La seconda volta non c'e' nulla da fare e non deve fallire: nel cluster gira
# a ogni riavvio del pod.
for volta in prima seconda; do
    echo "Migrazioni, $volta volta"
    docker run --rm "${OPZIONI[@]}" "$IMMAGINE" python3 -m src.migrazioni \
        || fallisci "le migrazioni falliscono ($volta volta)"
done

docker run -d --name "$NOME" "${OPZIONI[@]}" -p "127.0.0.1::$PORTA_CONTENITORE" \
    "$IMMAGINE" > /dev/null
# Senza "|| fallisci", con set -e lo script si chiuderebbe qui se l'app e' gia'
# terminata, e la pulizia cancellerebbe i log che spiegano il perche'.
porta=$(docker port "$NOME" "$PORTA_CONTENITORE/tcp" | head -n 1 | sed 's/.*://') \
    || fallisci "il contenitore dell'app non e' in esecuzione"
readonly BASE="http://127.0.0.1:$porta"

pronto=no
for _ in $(seq "$TENTATIVI"); do
    if curl --max-time "$MAX_RISPOSTA" -fsS -o /dev/null "$BASE/health/ready" 2> /dev/null; then
        pronto=si
        break
    fi
    sleep "$ATTESA"
done
[ "$pronto" = si ] || fallisci "/health/ready non risponde 200 dopo $TENTATIVI tentativi"

for percorso in health/live docs docs/scalar openapi.json menu/elenco-piatti \
    menu/ingredienti menu/ricette menu/settimane; do
    # Se curl fallisce, il suo codice di uscita si aggiunge a quello HTTP e ci
    # pensa la riga sotto: con il corpo bloccato, %{http_code} da solo vale 200.
    ottenuto=$(curl --max-time "$MAX_RISPOSTA" -s -o /dev/null -w '%{http_code}' "$BASE/$percorso" || echo " (curl: $?)")
    [ "$ottenuto" = 200 ] || fallisci "/$percorso risponde $ottenuto, atteso 200"
done

# 200 con un elenco vuoto vorrebbe dire migrazioni passate senza il dataset.
piatti=$(curl --max-time "$MAX_RISPOSTA" -s "$BASE/menu/elenco-piatti") \
    || fallisci "/menu/elenco-piatti non risponde"
[[ "$piatti" == *'"id":'* ]] || fallisci "/menu/elenco-piatti e' vuoto"

echo "OK: $IMMAGINE verificata"
