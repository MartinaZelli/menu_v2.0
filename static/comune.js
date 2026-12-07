// Codice condiviso dalle tre pagine (generatore, gestione piatti, storico).
//
// E' un normale script, non un modulo ES: niente build step, viene incluso con
// <script src="comune.js"> prima dello script della pagina, e le funzioni
// qui sotto diventano globali.

"use strict";

// Chiavi senza accento: sono i nomi dei campi della tabella restituita dal
// server (Pasti_settimana). Le etichette con l'accento servono solo a video.
const GIORNI_KEY = ["lunedi", "martedi", "mercoledi", "giovedi", "venerdi", "sabato", "domenica"];
const GIORNI_NOMI = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"];
const MOMENTI = ["pranzo", "cena"];

// Id sentinella dei pasti senza un piatto in archivio (vedi src/service.py).
const ID_SEGNAPOSTO = 999;

// --- Sicurezza ---------------------------------------------------------------

// Ogni valore che arriva dal database e finisce in innerHTML passa di qui.
// Senza, un piatto chiamato "<img src=x onerror=...>" verrebbe eseguito come
// codice nella pagina; anche solo un "<" in un nome romperebbe la tabella.
function escapeHtml(valore) {
    if (valore === null || valore === undefined) return "";
    return String(valore)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");
}

// --- Date --------------------------------------------------------------------
// Tutte in ORA LOCALE. toISOString() converte in UTC: in Italia, tra mezzanotte
// e l'una (le due d'estate) restituisce il giorno precedente. E new Date("2026-03-02")
// interpreta la stringa come mezzanotte UTC, non locale.

function dataDaIso(testo) {
    const [anno, mese, giorno] = testo.split("-").map(Number);
    return new Date(anno, mese - 1, giorno);
}

function formattaDataLocale(data) {
    const mm = String(data.getMonth() + 1).padStart(2, "0");
    const gg = String(data.getDate()).padStart(2, "0");
    return `${data.getFullYear()}-${mm}-${gg}`;
}

// getDay() conta da domenica = 0; (giorno + 6) % 7 conta da lunedi' = 0.
function lunediDi(data) {
    const risultato = new Date(data.getFullYear(), data.getMonth(), data.getDate());
    risultato.setDate(risultato.getDate() - (risultato.getDay() + 6) % 7);
    return risultato;
}

function descriviData(data) {
    return data.toLocaleDateString("it-IT", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

// Stagione proposta per una data: e' solo un suggerimento iniziale del select.
function stagionePerData(data) {
    const mese = data.getMonth() + 1;
    if (mese >= 6 && mese <= 9) return "estate";
    if (mese >= 11 || mese <= 3) return "inverno";
    return "mezza stagione";
}

// --- Piatti ------------------------------------------------------------------

function classeProteina(proteina) {
    if (!proteina) return "";
    return `color-${proteina.toLowerCase().replaceAll(" ", "-")}`;
}

function eSegnapostoManca(pasto) {
    return pasto.id === ID_SEGNAPOSTO && pasto.nome.startsWith("Manca ");
}

// HTML e classi della card di un pasto, condivisi da generatore e storico.
// Tre casi: piatto dell'archivio, segnaposto "Manca ..." del generatore,
// pasto scritto a mano (id sentinella con un nome libero).
function cardPiatto(pasto) {
    if (!pasto) {
        return { classi: "", html: `<span class="vuoto">Vuoto</span>` };
    }
    if (eSegnapostoManca(pasto)) {
        return {
            classi: "manca",
            html: `<div><strong>⚠️ ${escapeHtml(pasto.nome)}</strong></div>
                   <div class="dettagli">nessun piatto adatto ai filtri</div>`,
        };
    }
    if (pasto.id === ID_SEGNAPOSTO) {
        const proteina = pasto.proteina ? `<br><em>${escapeHtml(pasto.proteina)}</em>` : "";
        return {
            classi: `manuale ${classeProteina(pasto.proteina)}`,
            html: `<div><strong>${escapeHtml(pasto.nome)}</strong>${proteina}</div>
                   <div class="dettagli">✍️ inserito a mano</div>`,
        };
    }
    return {
        classi: classeProteina(pasto.proteina),
        html: `<div><strong>${escapeHtml(pasto.nome)}</strong><br><em>${escapeHtml(pasto.proteina || "contorno")}</em></div>
               <div class="dettagli">⏱️ ${escapeHtml(pasto.tempo)} min</div>`,
    };
}

// Intestazione della tabella settimanale: giorni con la data sotto.
function intestazioneSettimana(lunedi) {
    let html = `<tr><th style="width:10%">Pasto</th>`;
    for (let i = 0; i < 7; i++) {
        const giorno = new Date(lunedi);
        giorno.setDate(lunedi.getDate() + i);
        html += `<th>${GIORNI_NOMI[i]}<br><span style="font-weight:normal; font-size:0.8em">${giorno.getDate()}/${giorno.getMonth() + 1}</span></th>`;
    }
    return html + "</tr>";
}

// --- Interfaccia -------------------------------------------------------------

// Barra di navigazione unica: aggiungere una pagina significa toccare solo qui.
const PAGINE = [
    { href: "index.html", testo: "🏠 Generatore Menu" },
    { href: "piatti.html", testo: "🍲 Gestione Piatti" },
    { href: "storico.html", testo: "📚 Menu salvati" },
];

function disegnaNav() {
    const nav = document.getElementById("nav");
    if (!nav) return;
    // "/" serve index.html: StaticFiles(html=True) in main.py.
    const corrente = location.pathname.split("/").pop() || "index.html";
    nav.innerHTML = PAGINE.map(p =>
        `<a href="${p.href}" class="${p.href === corrente ? "attiva" : ""}">${p.testo}</a>`
    ).join("");
}

// Messaggio temporaneo in basso a destra, al posto degli alert() che
// bloccano la pagina finche' non si clicca OK.
let timerMessaggio = null;
function mostraMessaggio(testo, tipo = "ok") {
    let box = document.getElementById("messaggio");
    if (!box) {
        box = document.createElement("div");
        box.id = "messaggio";
        document.body.appendChild(box);
    }
    box.textContent = testo;  // textContent: nessun HTML interpretato
    box.className = tipo;
    box.style.display = "block";
    clearTimeout(timerMessaggio);
    timerMessaggio = setTimeout(() => { box.style.display = "none"; }, tipo === "errore" ? 7000 : 4000);
}

// Estrae un messaggio leggibile da una risposta di errore di FastAPI, che
// puo' avere "detail" stringa (HTTPException) o lista (422 di validazione).
async function messaggioErrore(risposta) {
    const corpo = await risposta.json().catch(() => ({}));
    if (typeof corpo.detail === "string") return corpo.detail;
    if (corpo.detail && corpo.detail.messaggio) return corpo.detail.messaggio;
    return `Operazione non riuscita (codice ${risposta.status}).`;
}

document.addEventListener("DOMContentLoaded", disegnaNav);
