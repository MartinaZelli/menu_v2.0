---
paths:
  - "**/Dockerfile"
  - "**/.dockerignore"
  - "docker-compose.yml"
  - "deploy/**"
  - ".github/workflows/**"
  - "backend/requirements*.txt"
  - "frontend/nginx.conf"
  - ".trivyignore"
  - ".github/dependabot.yml"
---

# Immagini, instradamento e rilascio

- **Instradamento in tre posti**: `/menu`, `/docs`, `/openapi.json` al backend, il resto al frontend, `/health` non instradato. Ingress in `deploy/chart/values.yaml`, proxy in `deploy/compose/proxy.conf`, HAProxy proposto nella issue iac-homelab-opentofu-ansible#1. Cambiarne uno significa cambiarli tutti.
- **Label OCI in fondo** a entrambi i Dockerfile, con `ARG GIT_SHA` e `org.opencontainers.image.revision`: `revision` cambia a ogni commit e, più in alto, invaliderebbe i layer di `apk add`/`pip install`.
- `backend/requirements.txt` fissa con `==` tutte le versioni, anche le indirette. Per aggiornare: seguire la procedura in testa al file (build senza cache, verifiche, `pip freeze` dall'immagine).
- Immagini e chart si pubblicano solo da una GitHub release il cui tag `vX.Y.Z` (prerelease ammessa) punta a un commit su `main`; altrimenti il workflow fallisce. Le immagini prendono **esattamente** il tag della release (`menu:vX.Y.Z`, `menu-frontend:vX.Y.Z`), mai `latest`; il chart prende `X.Y.Z` come `version` e `vX.Y.Z` come `appVersion`, che è il tag delle immagini nel chart. `version`/`appVersion` restano `0.0.0` nel repo. Il tag `:v2` del lab Kubernetes non si tocca.
- Il chart impone uid 1000 al backend e 101 al frontend, root filesystem in sola lettura e nessuna capability: un'immagine che scrive su disco fuori da `/tmp` (frontend) o in assoluto (backend) si rompe nel cluster.
- `docker-compose.yml` serve allo sviluppo locale e non definisce MySQL: `DB_HOST` deve puntare a un database esterno. Il `.env` serve a due cose distinte: Compose lo legge per interpolare `${HOST_IP}` e `env_file:` lo inietta nei container. Senza `HOST_IP` la porta del proxy finisce su tutte le interfacce, con un solo warning.
- Le migrazioni nel cluster girano come initContainer `migrate` prima dell'app (nessun hook Helm): con un hook post-upgrade il codice nuovo partirebbe prima dello schema nuovo.
- **Backup del database** (`backup.enabled`, spento): `backup.enabled` è l'unico interruttore, `templates/common.yaml` accende CronJob e PVC. Lo script sta in `values.yaml`: dopo una modifica va riprovato con un dump vero (compreso il fallimento). Il PVC è montato anche in MySQL e va lasciato così: senza, resta `Pending` e l'upgrade con attesa fallisce. L'etichetta del pod è `controller: backup`, mai `menu` (il Service gli manderebbe traffico). Una tabella nuova con dati dell'utente va aggiunta al conteggio nei passi di ripristino del README.
- **Controlli in un posto solo**: un controllo nuovo va in `controlli.yml`, non in `ci.yml` o `publish.yml`, che lo richiamano. Niente `concurrency` in `controlli.yml`: vede il nome di chi lo richiama e una release potrebbe annullarsi da sola.
- **Release senza cache Docker**: `publish.yml` non usa cache e `controlli.yml` non la legge quando l'evento è `release`, altrimenti `apk add` riuserebbe pacchetti vecchi senza le correzioni di sicurezza.
- **Nomi dei controlli**: `controlli / backend`, `controlli / immagine-backend`, `controlli / immagine-frontend`, `controlli / chart` sono obbligatori per unire su `main` (ruleset `proteggi-main` su GitHub: Settings > Rules > Rulesets). Il nome è `<job di ci.yml> / <job di controlli.yml>`. Se si rinomina, si toglie o si aggiunge un job, avvisare l'utente che va aggiornato anche il ruleset: con un nome vecchio le PR restano bloccate in attesa.
- **Scansione e aggiornamenti**: `scansione.yml` (Trivy) è separata da `controlli.yml`; blocca la release (la richiama `publish.yml`) e di proposito non il merge; le eccezioni stanno in `.trivyignore`, con motivo e scadenza. `.github/dependabot.yml` ignora i salti di serie (Python 3.12, nginx 1.30, MySQL 8.4): chi cambia serie aggiorna anche lì.
- Versioni di immagini base, action e strumenti: verificare l'ultima release alla fonte ufficiale prima di fissarle.
