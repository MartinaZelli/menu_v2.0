import uvicorn
from fastapi import FastAPI

from src import health, router
from src.config import CONFIG, stampa_diagnostica, verifica_o_esci
from src.documentazione import registra_documentazione

# Niente ReDoc: oltre a Swagger basta un'unica interfaccia di riferimento
# (Scalar), e /redoc non verrebbe comunque instradato dall'Ingress (al
# backend arrivano solo /menu, /docs e /openapi.json).
app = FastAPI(redoc_url=None)
# Nessun middleware CORS, di proposito: pagine e API stanno sullo stesso host,
# quindi il browser non ne ha bisogno, e senza autenticazione aprirlo
# lascerebbe leggere e scrivere i dati a qualunque sito visitato dall'utente.
# Se servisse un client su un'altra origine: un elenco preciso, mai "*".
app.include_router(health.router)
app.include_router(router.router)
registra_documentazione(app)

def main() -> None:
    # La diagnostica sta qui e non a livello di modulo perche' verifica_o_esci
    # puo' terminare il processo: eseguirla all'import farebbe fallire anche i
    # test e qualunque strumento che importi main.
    stampa_diagnostica(CONFIG)
    verifica_o_esci(CONFIG)
    uvicorn.run(app, host="0.0.0.0", port=8000)

if __name__ == "__main__":
    main()
