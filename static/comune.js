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

function descriviData(data) {
    return data.toLocaleDateString("it-IT", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

// La settimana puo' partire da qualunque giorno: le chiavi della tabella
// restano i nomi dei giorni, cambia l'ordine (stessa logica di giorni_dal()
// in src/service.py). Restituisce gli indici 0..6 in GIORNI_KEY.
function ordineGiorni(dataInizio) {
    // getDay() conta da domenica = 0; (giorno + 6) % 7 conta da lunedi' = 0.
    const inizio = (dataInizio.getDay() + 6) % 7;
    return [0, 1, 2, 3, 4, 5, 6].map(i => (inizio + i) % 7);
}

function chiaviInOrdine(dataInizio) {
    return ordineGiorni(dataInizio).map(i => GIORNI_KEY[i]);
}

// Spostamento "per posizione": il 1° giorno del menu va sul 1° giorno della
// nuova data, il 2° sul 2°, e cosi' via. Cosi' la sequenza resta intatta,
// compresi gli avanzi cucinati il giorno prima di essere mangiati.
function rimappaGiorno(giorno, daData, aData) {
    const posizione = chiaviInOrdine(daData).indexOf(giorno);
    return chiaviInOrdine(aData)[posizione];
}

function rimappaTabella(tabella, daData, aData) {
    const nuova = {};
    for (const giorno of GIORNI_KEY) {
        nuova[rimappaGiorno(giorno, daData, aData)] = tabella[giorno];
    }
    return nuova;
}

// Stagione proposta per una data: e' solo un suggerimento iniziale.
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

function ruoloDi(piatto) {
    return piatto && piatto.ruolo === "contorno" ? "contorno" : "pietanza";
}

function eSegnapostoManca(pasto) {
    return pasto.id === ID_SEGNAPOSTO && pasto.nome.startsWith("Manca ");
}

// HTML e classi della card di un piatto del menu, condivisi da generatore e
// storico. Casi: piatto dell'archivio, segnaposto "Manca ..." del generatore,
// pasto fuori archivio (id sentinella con un nome libero); il contorno ha in
// piu' una classe propria e un'icona.
function cardPiatto(pasto, ruolo = ruoloDi(pasto)) {
    if (!pasto) {
        return { classi: ruolo, html: `<div class="vuoto">Vuoto</div>` };
    }
    if (ruolo === "contorno") {
        // Niente colore della proteina sul contorno: ha il suo stile in comune.css.
        const card = cardPerTipo(pasto, "🥦 ");
        return { classi: `contorno ${card.classi.replace(/color-\S+/, "")}`, html: card.html };
    }
    const card = cardPerTipo(pasto, "");
    return { classi: `pietanza ${card.classi}`, html: card.html };
}

// Struttura comune: nome in alto (troncato dal CSS dopo 2-3 righe), una
// riga di dettagli in basso. Il nome intero va nell'attributo title, che il
// browser mostra al passaggio del mouse.
function schedaInterna(nome, dettagli) {
    return `<div class="nome" title="${escapeHtml(nome)}">${escapeHtml(nome)}</div>
            <div class="dettagli">${dettagli}</div>`;
}

function cardPerTipo(pasto, icona) {
    const proteina = pasto.proteina ? `${escapeHtml(pasto.proteina)} · ` : "";
    if (eSegnapostoManca(pasto)) {
        return { classi: "manca", html: schedaInterna(`⚠️ ${pasto.nome}`, "nessun piatto adatto ai filtri") };
    }
    if (pasto.id === ID_SEGNAPOSTO) {
        // Scritto a mano, oppure staccato da un piatto poi modificato o
        // eliminato: in entrambi i casi non corrisponde all'archivio attuale.
        return {
            classi: `manuale ${classeProteina(pasto.proteina)}`,
            html: schedaInterna(`${icona}${pasto.nome}`, `${proteina}📌 fuori archivio`),
        };
    }
    return {
        classi: classeProteina(pasto.proteina),
        html: schedaInterna(`${icona}${pasto.nome}`, `${proteina}⏱️ ${escapeHtml(pasto.tempo)} min`),
    };
}

// Su schermi stretti 8 colonne (pasto + 7 giorni) non stanno: la tabella si
// "gira", con i giorni sulle righe e pranzo/cena sulle colonne. Stessa soglia
// della media query in comune.css.
const VISTA_COMPATTA = window.matchMedia("(max-width: 700px)");

function etichettaGiorno(dataInizio, posizione) {
    const giorno = new Date(dataInizio);
    giorno.setDate(dataInizio.getDate() + posizione);
    const nome = GIORNI_NOMI[ordineGiorni(dataInizio)[posizione]];
    return `${nome}<br><span class="data-giorno">${giorno.getDate()}/${giorno.getMonth() + 1}</span>`;
}

// HTML di <thead> e <tbody> della settimana. cella(giorno, momento) restituisce
// un <td> completo: generatore e storico decidono cosa metterci dentro.
function tabellaSettimana(dataInizio, cella) {
    const giorni = chiaviInOrdine(dataInizio);
    if (VISTA_COMPATTA.matches) {
        const testa = `<tr><th class="col-giorno">Giorno</th>${MOMENTI.map(m => `<th>${m}</th>`).join("")}</tr>`;
        const corpo = giorni.map((g, i) =>
            `<tr><td class="momento">${etichettaGiorno(dataInizio, i)}</td>${MOMENTI.map(m => cella(g, m)).join("")}</tr>`
        ).join("");
        return { testa, corpo };
    }
    const testa = `<tr><th class="col-giorno">Pasto</th>${giorni.map((_, i) => `<th>${etichettaGiorno(dataInizio, i)}</th>`).join("")}</tr>`;
    const corpo = MOMENTI.map(m =>
        `<tr><td class="momento">${m.toUpperCase()}</td>${giorni.map(g => cella(g, m)).join("")}</tr>`
    ).join("");
    return { testa, corpo };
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
