---
paths:
  - "backend/tests/**"
---

# Test del backend

- `tests/conftest.py` usa SQLite in memoria con tre dettagli che non vanno rimossi: `StaticPool` (il database in memoria vive nella singola connessione), `check_same_thread=False` (`TestClient` gira in un altro thread) e `PRAGMA foreign_keys=ON` (SQLite non applica le FK di default: senza, il test sull'eliminazione di un piatto referenziato passerebbe anche con il bug presente).
- Gli endpoint si testano con il fixture `client`, che sostituisce `get_db` con `app.dependency_overrides`.
- SQLite non cattura `VARCHAR` troppo corti, differenze di collation e soprattutto gli errori `Unknown column`: la smoke test sullo stack reale (`docker compose up` + `GET /menu/elenco-piatti`) resta indispensabile.
- I test si lanciano da `backend/` con `-W error`: un warning è un errore anche in CI.
- Le pagine non si testano qui: le verifica `frontend/verifica_immagine.sh` sull'immagine del frontend.
