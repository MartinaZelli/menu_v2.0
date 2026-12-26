---
paths:
  - "frontend/**"
---

# Frontend: regole

- Ogni valore che arriva dal database e finisce in `innerHTML` passa da `escapeHtml()`.
- Le date si calcolano in **ora locale**, mai con `toISOString()` (fra mezzanotte e l'una darebbe il giorno prima).
- Le API si chiamano con percorsi **relativi** sotto `/menu`: niente host, porte o URL assoluti nel codice.
- Le pagine chiamano le API con `chiamaServer()` di `comune.js`, mai con `fetch()`: è lì che si gestisce la fine della sessione. Un nuovo editor gestisce la sua bozza con `gestisciBozza()`, senza leggere o scrivere `sessionStorage` da sé.
- Nessun build step, nessun modulo ES, nessuna dipendenza npm: `comune.js` è uno script normale e le sue funzioni sono globali.
- Una pagina nuova va aggiunta ai controlli di `verifica_immagine.sh`.
- `nginx.conf` mantiene `Cache-Control: no-cache` con `always` e nessun fallback su `index.html` per i percorsi sconosciuti.
- L'immagine deve continuare a girare con root filesystem in sola lettura, `--cap-drop ALL`, utente 101 e `/tmp` scrivibile: è come la fa girare il chart.
