---
paths:
  - "backend/src/database.py"
  - "backend/src/migrations/**"
  - "backend/src/migrazioni.py"
  - "backend/popola_db.py"
  - "backend/data_piatti.py"
  - "backend/bozze_ricette/**"
---

# Schema, migrazioni e dataset

- **Aggiungere una colonna a un modello ORM è la modifica più pericolosa del repo.** `Base.metadata.create_all()` non esegue `ALTER TABLE` e i laboratori hanno volumi persistenti: la colonna non comparirebbe e ogni query fallirebbe con `Unknown column`. L'app partirebbe comunque (l'engine è lazy) e le sonde su file statici resterebbero verdi.
- Ogni modifica a un modello ORM richiede una **nuova revisione** in `src/migrations/versions/`: `test_lo_schema_delle_migrazioni_coincide_con_i_modelli_orm` fallisce se schema e modelli divergono.
- Le revisioni già scritte **non si modificano** e non importano né i modelli né `data_piatti.py`: sono fotografie. Un piatto nuovo nel dataset = una revisione nuova.
- Ogni revisione **crea o aggiunge solo ciò che manca** (adotta un database creato da `popola_db.py`) e deve essere **compatibile con la versione precedente dell'app**: nel cluster il codice vecchio gira per qualche secondo sullo schema nuovo (prima si aggiunge, in una release successiva si toglie).
- `popola_db.py` e le migrazioni sono due modi di creare il database, da tenere allineati: `popola_db.py` allinea al dataset e **cancella**, le migrazioni inseriscono solo ciò che manca. `popola_db.py` non inserisce le ricette e non aggiunge colonne.
- `popola_db.py` svuota `pasti_salvati` di default perché `pasti_salvati.piatto_id` è una FK senza `ON DELETE`: non togliere lo svuotamento senza risolvere la FK. Esce con codice 1 se fallisce, e la riga `Sincronizzazione database completata.` è cercata testualmente dal lab Kubernetes.
- Le ricette del dataset vengono da `bozze_ricette/ricette.py`; la `0006` ne contiene una copia congelata: cambiare la bozza dopo il rilascio richiede una revisione nuova.
