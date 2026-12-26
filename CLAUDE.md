# CLAUDE.md

Guida per Claude Code in questo repository. Qui solo ciò che vale per tutto il progetto; il resto è vicino al codice:

- [backend/CLAUDE.md](backend/CLAUDE.md): API FastAPI, database, migrazioni, algoritmo di generazione (si carica quando si lavora in `backend/`);
- [frontend/CLAUDE.md](frontend/CLAUDE.md): pagine HTML/JS e immagine nginx (si carica quando si lavora in `frontend/`);
- [.claude/rules/](.claude/rules/): regole operative brevi. `laboratori.md` vale sempre; le altre si caricano da sole quando si tocca un file del loro ambito (`paths:` nel frontmatter).

## Il progetto

Generatore di menù settimanali con archivio dei piatti, ricette, storico e lista della spesa. Due applicazioni, due immagini, rilasciate insieme con la stessa versione:

| Cartella | Cosa | Immagine | Porta |
|---|---|---|---|
| `backend/` | FastAPI + SQLAlchemy + MySQL; API sotto `/menu`, Swagger su `/docs`, Scalar su `/docs/scalar`, sonde `/health/*` | `ghcr.io/martinazelli/menu` | 8000 |
| `frontend/` | pagine HTML/JS vanilla, nessun build step, servite da nginx non privilegiato | `ghcr.io/martinazelli/menu-frontend` | 8080 |

Il frontend chiama le API con percorsi **relativi** (`/menu/...`): le due applicazioni stanno sullo stesso host e la divisione è per percorso. `/menu`, `/docs` e `/openapi.json` vanno al backend, tutto il resto al frontend, `/health` non è instradato. La stessa regola è scritta in tre posti, da tenere allineati: l'Ingress in [deploy/chart/values.yaml](deploy/chart/values.yaml), il proxy di sviluppo in [deploy/compose/proxy.conf](deploy/compose/proxy.conf) e la proposta per HAProxy nella issue [iac-homelab-opentofu-ansible#1](https://github.com/MartinaZelli/iac-homelab-opentofu-ansible/issues/1).

Nella radice restano solo ciò che riguarda entrambe: `docker-compose.yml` (sviluppo locale), `deploy/` (chart Helm e configurazione del proxy), `.github/workflows/`, `README.md`.

## Regola primaria: i laboratori NON si toccano

Il progetto fa da appoggio a laboratori di studio che vivono in repo separati. Non modificarli mai: sono materiale di studio e i passaggi vanno fatti a mano. Il dettaglio, con i vincoli che il codice deve rispettare, è in [.claude/rules/laboratori.md](.claude/rules/laboratori.md).

## Comandi

```bash
# Backend: ambiente, test, linter (tutto da backend/)
cd backend
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dev.txt
./.venv/bin/python -m pytest -W error                    # SQLite in memoria, nessun database
./.venv/bin/python -m pytest tests/test_popola_db.py -v  # un file
./.venv/bin/python -m pytest -k "duplicato"              # per nome
./.venv/bin/ruff check .
python3 main.py                                          # API su 0.0.0.0:8000, serve un MySQL
PYTHONPATH=. python3 popola_db.py                        # popolamento distruttivo (compose, lab)
python3 -m src.migrazioni                                # migrazioni Alembic (cluster)

# Backend: immagine e verifica su un MySQL usa e getta (dalla radice)
docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) -t menu:locale backend
backend/verifica_immagine.sh menu:locale

# Frontend: immagine e verifica (dalla radice)
docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) -t menu-frontend:locale frontend
frontend/verifica_immagine.sh menu-frontend:locale

# Stack locale: backend, frontend e proxy su ${HOST_IP}:8000 (serve un .env e un MySQL esterno)
docker compose up --build
docker compose run --rm popola-db

# Chart Helm
helm repo add bjw-s https://bjw-s-labs.github.io/helm-charts/
helm dependency build deploy/chart
helm lint deploy/chart --strict
helm template menu deploy/chart --set ingress.main.enabled=true
```

Verifica manuale: le pagine su `http://<HOST_IP>:8000/`, le API su `/docs` (Swagger) e `/docs/scalar` (Scalar).

## Rilascio e deploy

- I controlli (ruff, pytest, verifica delle due immagini, chart) stanno solo in [.github/workflows/controlli.yml](.github/workflows/controlli.yml), richiamato da `ci.yml` (ogni PR, push a `main`) e da `publish.yml` (release).
- Immagini e chart si pubblicano **solo** pubblicando una GitHub release ([.github/workflows/publish.yml](.github/workflows/publish.yml)): dopo il merge su `main` si crea il tag `vX.Y.Z` (suffisso di prerelease ammesso, es. `v1.3.0-rc1`) e la release. Il workflow verifica il formato del tag e che il suo commit sia su `main` (altrimenti fallisce), esegue i controlli, poi pubblica `menu:vX.Y.Z` e `menu-frontend:vX.Y.Z` (il tag delle immagini è **il tag della release**, nessun `latest`) e il chart `X.Y.Z` (senza `v`: Helm vuole SemVer). Mai su push a `main`.
- `version` e `appVersion` in `Chart.yaml` restano `0.0.0`: li imposta il workflow (`version` = `X.Y.Z`, `appVersion` = `vX.Y.Z`), e il tag delle immagini del chart è `{{ .Chart.AppVersion }}`: il chart `X.Y.Z` installa le immagini `vX.Y.Z`.
- Il chart si aspetta un Secret `menu-secrets` (chiavi `root-password`, `db-password`) creato dal cluster.
- **Cluster homelab** (Flux): installa `oci://ghcr.io/martinazelli/charts/menu` a una versione fissata nel repo GitOps.
- **Laboratori**: vedi [.claude/rules/laboratori.md](.claude/rules/laboratori.md).
- GHCR crea i pacchetti nuovi come privati: `menu-frontend` va reso pubblico una volta, dopo la prima release.

## Convenzioni

- Codice, identificatori, commenti, messaggi di commit e documentazione sono in **italiano**.
- I commenti spiegano il **perché** delle scelte non ovvie, non il cosa: quelli esistenti sono lì di proposito.
- Una modifica che richiede un intervento in un laboratorio va annotata in `NOTE_LAB.md` (non versionato, nella radice) e lasciata a chi studia.
