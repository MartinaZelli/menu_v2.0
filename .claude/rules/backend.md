---
paths:
  - "backend/main.py"
  - "backend/src/**/*.py"
---

# Backend: regole del codice

- **Chi apre chiude**: la sessione arriva con `Depends(get_db)`; endpoint e service non chiamano mai `db.close()`. I service ricevono la sessione come parametro.
- **Nessun modulo nuovo nella radice di `backend/`**: va in `src/` (il Dockerfile copia `src/` intero e i file della radice uno per uno).
- **Rotte nuove solo sotto `/menu`** (o `/docs`): sono gli unici prefissi che Ingress, proxy di compose e HAProxy mandano al backend. Nessun mount di file statici: le pagine stanno nell'immagine del frontend.
- **Gli enum non arrivano al database**: le colonne sono `String` e i confronti sono sui valori stringa. Estrarre `.value` solo con `valore_enum()` di `src/enums.py`. Cambiare un `value` rompe in silenzio il matching dei record già scritti.
- **Chiavi dei pasti**: il servizio indicizza con `f"{giorno}_{momento}"` e `giorno` **senza** accento (`lunedi`), mentre `Giorni_settimana` li usa **con** l'accento (`lunedì`); `service.py` normalizza con `.replace("ì", "i")`. Rispettare entrambe le convenzioni.
- **`id=999` è un sentinella** (`ID_SEGNAPOSTO` in `src/costanti.py`): `salva_menu_settimanale()` lo salva come `nome_manuale` + `proteina_manuale` con `piatto_id=None`, e lo storico lo rilegge come segnaposto. Vale per i "Manca …", i pasti scritti a mano e i piatti staccati. Ogni codice che manipola i piatti deve gestirlo.
- **Nessuna `relationship` dal genitore verso le righe di ricetta**: con una relationship caricata l'ORM, al delete del genitore, metterebbe a NULL la foreign key invece di lasciar lavorare l'`ON DELETE CASCADE`, su cui conta `popola_db.py`.
- `componi_lista()` in `src/lista_spesa.py` resta **pura** e si testa senza database; `src/ricette.py` non fa commit (scrive nella transazione di chi chiama).
- Le sonde in `src/health.py` restano `def`, non `async def`.
