FROM nginx/nginx-unprivileged:1.30.9-alpine3.24-slim

# Il default.conf dell'immagine viene sostituito; index.html e 50x.html di
# default si cancellano perche' non devono restare serviti (50x.html -> 404).
# La base e' gia' non-root (uid 101): la cancellazione e l'aggiornamento dei
# pacchetti richiedono root. apk upgrade: la base non viene ricostruita a ogni
# correzione di sicurezza di Alpine. nginx resta alla versione della base.
USER root
RUN apk upgrade --no-cache
RUN rm -f /usr/share/nginx/html/index.html /usr/share/nginx/html/50x.html
USER 101

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY static/ /usr/share/nginx/html/

# Le label stanno in fondo di proposito: revision cambia a ogni commit e
# invaliderebbe i layer sopra.
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.source="https://github.com/MartinaZelli/menu_v2.0"
LABEL org.opencontainers.image.description="Gestione Menù v2 — frontend statico (nginx)"
LABEL org.opencontainers.image.revision="${GIT_SHA}"
