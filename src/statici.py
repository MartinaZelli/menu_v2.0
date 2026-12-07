"""File statici del frontend serviti con l'obbligo di riconvalida.

StaticFiles di Starlette manda Last-Modified ed ETag, ma nessun Cache-Control.
Senza Cache-Control il browser applica la "freschezza euristica" (RFC 9111,
4.2.2): considera valida la copia in cache per circa il 10% del tempo passato
dall'ultima modifica del file, e in quel periodo non interpella il server.
Risultato: dopo un rilascio l'utente continua a vedere le pagine vecchie per
ore o giorni, magari con un JavaScript che chiama endpoint che non esistono piu'.

"no-cache" NON vieta la cache: impone di riconvalidare a ogni uso. Il browser
rimanda l'ETag (If-None-Match) e, se il file non e' cambiato, il server
risponde 304 senza corpo. Per pagine di pochi KB il costo e' trascurabile.
"""
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope


class StaticFilesRiconvalidati(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        risposta = await super().get_response(path, scope)
        risposta.headers["Cache-Control"] = "no-cache"
        return risposta
