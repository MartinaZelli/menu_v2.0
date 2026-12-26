# Laboratori: non si toccano, e il codice non li deve rompere

Il progetto è di appoggio a laboratori di studio in repo separati:

- **Ansible** `ansible_ubuntu_docker_menu` (`/home/topina/Sviluppo/ansible_ubuntu_docker_menu`): clona il branch indicato da `GIT_VERSION` (oggi `feature/implementazioni`) e fa `docker compose up` dei servizi `app` e `popola-db`.
- **Ansible + OpenTofu** [iac-homelab-opentofu-ansible](https://github.com/MartinaZelli/iac-homelab-opentofu-ansible) (ruolo `costruzione_progetto`): stesso schema, clona `GIT_VERSION` (default `main` se non impostata) e mette HAProxy davanti alla porta 8000 con `LB_CHECK_PATH`. Il passaggio alle due immagini, ad Alembic e all'instradamento per percorso è proposto nella issue [#1](https://github.com/MartinaZelli/iac-homelab-opentofu-ansible/issues/1).
- **Kubernetes** [kubernetes-lab](https://github.com/MartinaZelli/kubernetes-lab) (cartella `manifests/`): consuma `ghcr.io/martinazelli/menu:v2`, un'unica immagine con API e pagine, costruita a mano. Il workflow di release non pubblica mai `:v2`. Il passaggio alle due immagini versionate, a un proxy nginx davanti al NodePort e ad Alembic è proposto nella issue [#1](https://github.com/MartinaZelli/kubernetes-lab/issues/1).

**Non modificarli mai.** I passaggi vanno fatti a mano da chi studia. Quando una modifica qui richiede un intervento là, si annota in `NOTE_LAB.md` (non versionato, nella radice); una issue nel loro repo si apre solo su richiesta esplicita.

## Vincoli che il codice di `main` deve rispettare

Verificati leggendo i repo dei laboratori.

1. Le env var `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` non cambiano nome. In Kubernetes arrivano da `envFrom`: una rinomina è invisibile fino al runtime.
2. `docker-compose.yml` resta nella radice con i servizi `app` e `popola-db` e `${HOST_IP}`: il ruolo Ansible elenca i servizi e punta `project_src` alla radice.
3. Immagine del backend: `/app/popola_db/popola_db.py` con `data_piatti.py` accanto, `WORKDIR /app`, import `from src.database import …` con `PYTHONPATH=/app`, `python3 -m src.migrazioni` per le migrazioni.
4. Backend sulla porta 8000, bind `0.0.0.0`, avvio via `CMD ["python3","main.py"]`.
5. Frontend sulla porta 8080, `/index.html` risponde 200 (sonda) e le pagine mantengono i loro nomi (`/piatti.html` è stato l'healthcheck di HAProxy).
6. `GET /menu/elenco-piatti` è la smoke test documentata nei laboratori.
7. `ARG GIT_SHA` + `LABEL org.opencontainers.image.revision` in entrambi i Dockerfile.
8. Nessuna env var **obbligatoria** nuova: solo facoltative con default.
9. Nessun modulo nuovo nella radice di `backend/`: il Dockerfile elenca quei file uno per uno e solo `src/` entra tutto. Un modulo nella radice supera il build e fallisce all'avvio con `ModuleNotFoundError`.

## Compatibilità con ciò che gira oggi

- Dalla separazione in poi `main` non produce più l'immagine unica: ricostruire `:v2` da `main` romperebbe il lab Kubernetes (niente pagine sulla 8000). Non farlo senza un intervento nel lab.
- Un lab Ansible che clona `main` senza `GIT_VERSION` fissata si rompe finché non applica la issue #1: HAProxy controlla `/piatti.html` sulla 8000, che ora risponde 404.
- `popola_db.py` non aggiunge colonne a un database esistente: i lab che aggiornano l'immagine devono passare dalle migrazioni `0003`/`0004`/`0005`/`0007` (vedi `NOTE_LAB.md`).
