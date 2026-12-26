# Alpine 3.20 e' fuori supporto dal 2026-04-01 (nessuna patch di sicurezza).
# 3.24 e' supportata fino al 2028-06-01; Python 3.12 fino al 2028-10-31.
FROM python:3.12-alpine3.24
# apk upgrade: l'immagine base non viene ricostruita a ogni correzione di
# sicurezza di Alpine, e senza resterebbero i pacchetti vecchi.
RUN apk upgrade --no-cache && apk add --no-cache \
    g++ \
    libffi-dev \
    mariadb-dev \
    gcc \
    musl-dev \
    mariadb-connector-c-dev

RUN mkdir /app
ADD requirements.txt /app
RUN pip install -r /app/requirements.txt
ADD src /app/src
ADD main.py /app
RUN mkdir /app/popola_db
ADD popola_db.py /app/popola_db
ADD data_piatti.py /app/popola_db
WORKDIR /app
# Senza un terminale Python bufferizza stdout: le righe [config] stampate
# all'avvio comparivano in `docker logs` / `kubectl logs` DOPO quelle di
# uvicorn, e un crash poteva perderle del tutto. Non bufferizzare rende i log
# immediati e nell'ordine in cui vengono scritti.
ENV PYTHONUNBUFFERED=1
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.source="https://github.com/MartinaZelli/menu_v2.0"
LABEL org.opencontainers.image.description="Gestione Menù v2 — backend FastAPI + MySQL"
LABEL org.opencontainers.image.revision="${GIT_SHA}"
CMD ["python3", "main.py"]
