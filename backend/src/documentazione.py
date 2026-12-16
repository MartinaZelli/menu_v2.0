"""Riferimento delle API con Scalar, accanto a Swagger.

Serve a chi costruisce altri client e vuole leggere le API senza il codice.
Sta sotto /docs/ perche' la regola di instradamento che manda /docs al
backend copre cosi' anche questa pagina, senza toccare l'Ingress.

Il JavaScript e' fissato a una versione: la pagina non puo' cambiare senza un
rilascio. Telemetria e chat dell'agente AI sono spente, cosi' la pagina non
manda nulla a terzi oltre al caricamento del bundle da jsDelivr.
"""

from fastapi import FastAPI
from scalar_fastapi import AgentScalarConfig, add_scalar_reference

PERCORSO_SCALAR = "/docs/scalar"
SCALAR_JS_URL = "https://cdn.jsdelivr.net/npm/@scalar/api-reference@1.88.0/dist/browser/standalone.js"


def registra_documentazione(app: FastAPI) -> None:
    add_scalar_reference(
        app,
        route=PERCORSO_SCALAR,
        scalar_js_url=SCALAR_JS_URL,
        telemetry=False,
        agent=AgentScalarConfig(disabled=True),
    )
