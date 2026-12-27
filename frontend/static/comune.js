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

// --- Server e sessione -------------------------------------------------------

const STATO_NON_TROVATO = 404;
const STATO_NON_RAGGIUNGIBILE = 503;
const STATO_NON_AUTENTICATO = 401;

// L'app sta dietro un proxy di login: a sessione finita le API rispondono 401,
// e solo ricaricando la pagina si passa dal login e si torna qui. Cio' che non
// e' ancora salvato si mette in sessionStorage, solo in quel momento.
// Una pagina che chiede conferma prima di uscire (beforeunload) deve tacere
// quando bozzeAlSicuro e' vero: ricaricando non si perde nulla.

const PREFISSO_BOZZA = "menu:bozza:";
const CHIAVE_RICARICA = "menu:ricarica-sessione";
// Se anche dopo il login le API rispondono 401, non si ricarica all'infinito.
const PAUSA_RICARICA_MS = 10000;

// Nome dell'editor -> funzione che ne restituisce i valori non salvati.
const bozze = new Map();
let controlloSessione = null;
let paginaInUscita = false;
// Vero mentre cio' che non e' salvato sta in sessionStorage e la pagina e' coperta.
let bozzeAlSicuro = false;

// L'indirizzo fa parte della chiave: una bozza torna solo sulla sua pagina.
function chiaveBozza(nome) {
    return `${PREFISSO_BOZZA}${location.pathname}${location.search}:${nome}`;
}

// Copre la pagina, che sotto non si puo' toccare. Si toglie solo con remove():
// Esc chiude comunque un <dialog> alla seconda pressione, e allora si riapre.
// testo e' una costante, non passa da escapeHtml().
function copriPagina(testo) {
    const dialogo = finestra("dialogo-attesa");
    dialogo.innerHTML = `<div class="corpo-finestra"><p>${testo}</p>
        <div class="bottoni"><button type="button" onclick="location.reload()">Ricarica</button></div></div>`;
    dialogo.onclose = () => dialogo.showModal();
    if (!dialogo.open) dialogo.showModal();
}

// L'unico punto che legge e cancella le bozze. Regola: una bozza sta in
// sessionStorage solo mentre la pagina NON si puo' modificare, cosi' non puo'
// sopravvivere a un salvataggio e poi coprire dati piu' nuovi.
// - caricamento: promessa che vale true se sono arrivati i dati che servono a
//   rimettere la bozza;
// - applica(valore): rimette la bozza nella pagina, controllandone la forma:
//   se non puo' lancia un errore; se l'utente deve sapere qualcosa (i dati sul
//   server sono cambiati) restituisce l'avviso da mostrare;
// - leggi(): i valori non salvati, o undefined; si chiama a fine sessione.
// Con una bozza in attesa la pagina resta coperta: se i dati non arrivano non
// si applica nulla, la bozza resta dov'e' e si puo' solo ricaricare.
async function gestisciBozza(nome, caricamento, applica, leggi) {
    const chiave = chiaveBozza(nome);
    let testo = null;
    try {
        testo = sessionStorage.getItem(chiave);
    } catch (errore) {
        console.error(errore);
    }
    if (testo !== null) {
        bozzeAlSicuro = true;
        copriPagina("Recupero delle modifiche non salvate…");
    }
    let caricato = false;
    try {
        caricato = await caricamento;
    } catch (errore) {
        console.error(errore);
    }
    if (testo !== null) {
        if (!caricato) {
            copriPagina("Non è stato possibile caricare i dati. Le modifiche non salvate sono conservate: ricarica per riprenderle.");
            return;
        }
        // Con due bozze in pagina la prima l'ha gia' tolta.
        document.getElementById("dialogo-attesa")?.remove();
        try {
            sessionStorage.removeItem(chiave);
            bozzeAlSicuro = false;
            const avviso = applica(JSON.parse(testo));
            if (avviso) mostraMessaggio(avviso, "errore");
        } catch (errore) {
            console.error(errore);
            mostraMessaggio("Non è stato possibile riprendere le modifiche non salvate.", "errore");
        }
    }
    bozze.set(nome, leggi);
}

// fetch() rigetta quando la rete manca, e il pulsante premuto non direbbe
// nulla. Si restituisce una risposta di errore: ogni chiamante la mostra gia'.
async function richiedi(indirizzo, opzioni) {
    try {
        return await fetch(indirizzo, opzioni);
    } catch (errore) {
        console.error(errore);
        const corpo = JSON.stringify({ detail: "Server non raggiungibile!" });
        return new Response(corpo, { status: STATO_NON_RAGGIUNGIBILE });
    }
}

// Come fetch, per le API dell'app. A sessione finita ricarica la pagina e la
// promessa resta in sospeso: chi chiama non deve mostrare errori mentre si va
// al login. Senza proxy di login (sviluppo, basic auth) il 401 torna a chi ha
// chiamato.
async function chiamaServer(indirizzo, opzioni) {
    const risposta = await richiedi(indirizzo, opzioni);
    if (risposta.status !== STATO_NON_AUTENTICATO) return risposta;

    // Un 401 non basta: la conferma e' del proxy. Una sola domanda anche se
    // falliscono piu' chiamate insieme.
    if (!controlloSessione) {
        // Una scheda nascosta non parte per il login: si aspetta che torni in
        // vista. Se intanto si e' rientrati altrove, la domanda lo dice.
        const inVista = document.visibilityState === "hidden"
            ? new Promise(ok => document.addEventListener("visibilitychange", ok, { once: true }))
            : Promise.resolve();
        controlloSessione = inVista.then(() => richiedi("/oauth2/auth", { cache: "no-store" }));
    }
    const prova = await controlloSessione;
    if (paginaInUscita) return new Promise(() => {});
    // WWW-Authenticate lo manda la basic auth, non il proxy di login: ricaricando,
    // al posto della pagina con le modifiche resterebbe un 401.
    if (prova.status !== STATO_NON_AUTENTICATO || prova.headers.has("WWW-Authenticate")) {
        controlloSessione = null;
        // Con la sessione valida (rientrati altrove) si riprova una volta: il
        // 401 e' del proxy, al backend la prima richiesta non e' arrivata.
        return prova.ok ? richiedi(indirizzo, opzioni) : risposta;
    }
    // Se lo storage non funziona si ricarica lo stesso.
    try {
        if (Date.now() - Number(sessionStorage.getItem(CHIAVE_RICARICA)) < PAUSA_RICARICA_MS) {
            controlloSessione = null;
            return risposta;
        }
        sessionStorage.setItem(CHIAVE_RICARICA, String(Date.now()));
    } catch (errore) {
        console.error(errore);
    }
    paginaInUscita = true;
    // Prima della fine del caricamento nessun editor e' registrato: non c'e' una bozza.
    bozzeAlSicuro ||= bozze.size > 0;
    for (const [nome, leggi] of bozze) {
        try {
            const valore = leggi();
            if (valore !== undefined) sessionStorage.setItem(chiaveBozza(nome), JSON.stringify(valore));
        } catch (errore) {
            bozzeAlSicuro = false;
            console.error(errore);
        }
    }
    // La bozza e' scritta: fino al ricaricamento la pagina non si tocca.
    copriPagina("Sessione scaduta: si va al login…");
    location.reload();
    return new Promise(() => {});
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

// --- Campo data gg/mm/aaaa ---------------------------------------------------
// <input type="date"> mostra la data nel formato della lingua del BROWSER, non
// della pagina: con un browser in inglese diventa mm/dd/yyyy, e lang="it" non
// basta a cambiarlo. Il campo visibile e' quindi un testo gg/mm/aaaa; accanto
// c'e' un <input type="date"> invisibile che tiene il valore AAAA-MM-GG (quello
// che leggono il resto della pagina e il server) e apre il calendario.

function testoDaIso(iso) {
    if (!iso) return "";
    const [anno, mese, giorno] = iso.split("-");
    return `${giorno}/${mese}/${anno}`;
}

// "8/12/2026" o "08/12/2026" -> "2026-12-08"; null se non e' una data vera
// (31/02 compreso: new Date la farebbe scivolare al 3 marzo).
function isoDaTesto(testo) {
    const parti = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(testo.trim());
    if (!parti) return null;
    const [giorno, mese, anno] = parti.slice(1).map(Number);
    const data = new Date(anno, mese - 1, giorno);
    if (data.getFullYear() !== anno || data.getMonth() !== mese - 1 || data.getDate() !== giorno) return null;
    return formattaDataLocale(data);
}

// Mentre si scrive: solo cifre, le barre le mette il campo.
function mascheraData(testo) {
    const cifre = testo.replace(/\D/g, "").slice(0, 8);
    return [cifre.slice(0, 2), cifre.slice(2, 4), cifre.slice(4)].filter(Boolean).join("/");
}

// HTML del campo. idValore e' l'id dell'input invisibile con il valore ISO:
// chi legge la data continua a usare document.getElementById(idValore).value.
function htmlCampoData(idValore, iso = "") {
    return `<span class="campo-data">
        <input type="text" inputmode="numeric" placeholder="gg/mm/aaaa" maxlength="10" autocomplete="off"
               value="${escapeHtml(testoDaIso(iso))}" aria-label="Data (gg/mm/aaaa)">
        <button type="button" class="btn-neutro btn-piccolo" title="Apri il calendario">📅</button>
        <input type="date" id="${idValore}" value="${escapeHtml(iso)}" tabindex="-1" aria-hidden="true">
    </span>`;
}

// Collega testo, calendario e valore. Un cambio valido (scritto o scelto dal
// calendario) arriva all'input invisibile come evento "change": chi ascolta
// quello (es. onchange="cambiaData()") non deve sapere nulla del testo.
function preparaCampoData(idValore) {
    const valore = document.getElementById(idValore);
    const campo = valore.closest(".campo-data");
    const testo = campo.querySelector("input[type=text]");
    testo.addEventListener("input", () => { testo.value = mascheraData(testo.value); });
    testo.addEventListener("change", () => {
        const iso = isoDaTesto(testo.value);
        if (!iso) {
            mostraMessaggio("Data non valida: scrivila come gg/mm/aaaa.", "errore");
            testo.value = testoDaIso(valore.value);  // torna all'ultima data buona
            return;
        }
        testo.value = testoDaIso(iso);
        if (iso === valore.value) return;
        valore.value = iso;
        valore.dispatchEvent(new Event("change"));
    });
    valore.addEventListener("change", () => { testo.value = testoDaIso(valore.value); });
    campo.querySelector("button").addEventListener("click", () => {
        // showPicker() apre il calendario nativo (Chrome 99+, Firefox 101+,
        // Safari 16+). Dove manca resta il campo di testo.
        if (typeof valore.showPicker === "function") valore.showPicker();
        else testo.focus();
    });
}

// Per impostare la data da codice: aggiorna valore e testo, senza "change".
function impostaCampoData(idValore, iso) {
    const valore = document.getElementById(idValore);
    valore.value = iso;
    valore.closest(".campo-data").querySelector("input[type=text]").value = testoDaIso(iso);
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
        const ricetta = pasto.ingredienti && pasto.ingredienti.length ? ` · 🧾 ${pasto.ingredienti.length}` : "";
        return {
            classi: `manuale ${classeProteina(pasto.proteina)}`,
            html: schedaInterna(`${icona}${pasto.nome}`, `${proteina}📌 fuori archivio${ricetta}`),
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

// --- Contorno -------------------------------------------------------------------

// Solo primi e secondi ricevono un contorno (vuole_contorno() in src/service.py).
const TIPOLOGIE_CON_CONTORNO = ["primo", "secondo"];

// La casella e' attiva solo dove la scelta ha effetto.
function aggiornaSpuntaContorno(tipologia, spunta) {
    spunta.disabled = !TIPOLOGIE_CON_CONTORNO.includes(tipologia.value);
    spunta.title = spunta.disabled ? "Il contorno si aggiunge solo a primi e secondi" : "";
}

// Da chiamare una volta per coppia. Chi poi cambia la tipologia da codice
// deve richiamare aggiornaSpuntaContorno(): .value non lancia "change".
function collegaSpuntaContorno(tipologia, spunta) {
    tipologia.addEventListener("change", () => aggiornaSpuntaContorno(tipologia, spunta));
    aggiornaSpuntaContorno(tipologia, spunta);
}

// Per un piatto nuovo si manda solo il "no": una casella lasciata com'era non
// e' una scelta, e nel database resta null.
function contornoPerNuovoPiatto(spunta) {
    return !spunta.disabled && !spunta.checked ? false : null;
}

// --- Ingredienti ---------------------------------------------------------------

// Devono coincidere con l'enum Unita di src/enums.py.
const UNITA = ["g", "ml", "pz"];

// Catalogo degli ingredienti gia' esistenti, condiviso dagli editor della pagina.
let catalogoIngredienti = [];

function chiaveIngrediente(nome) {
    // Stessa regola di chiave_ingrediente() in src/ingredienti.py.
    return nome.trim().toLowerCase();
}

function voceDelCatalogo(nome) {
    const chiave = chiaveIngrediente(nome);
    return catalogoIngredienti.find(i => chiaveIngrediente(i.nome) === chiave) || null;
}

// Carica il catalogo e riempie la <datalist> comune: e' lei che, mentre si
// scrive il nome, propone gli ingredienti esistenti filtrati per le lettere
// digitate. Una sola datalist per pagina, usata da tutte le righe.
async function caricaCatalogo() {
    const res = await chiamaServer("/menu/ingredienti");
    if (!res.ok) {
        mostraMessaggio(await messaggioErrore(res), "errore");
        return false;
    }
    catalogoIngredienti = await res.json();
    let lista = document.getElementById("catalogo-ingredienti");
    if (!lista) {
        lista = document.createElement("datalist");
        lista.id = "catalogo-ingredienti";
        document.body.appendChild(lista);
    }
    lista.innerHTML = catalogoIngredienti
        .map(i => `<option value="${escapeHtml(i.nome)}">${escapeHtml(i.unita)}${i.dispensa ? " · dispensa" : ""}</option>`)
        .join("");
    return true;
}

// Quantita' leggibile: oltre i 1000 g si passa ai kg, oltre i 1000 ml ai litri.
function formattaQuantita(quantita, unita) {
    const numero = (valore) => valore.toLocaleString("it-IT", { maximumFractionDigits: 2 });
    if (unita === "g" && quantita >= 1000) return `${numero(quantita / 1000)} kg`;
    if (unita === "ml" && quantita >= 1000) return `${numero(quantita / 1000)} l`;
    return `${numero(quantita)} ${unita}`;
}

// --- Editor degli ingredienti (righe) -------------------------------------------
// Usato dal dialogo "Modifica" dell'archivio e dall'editor dei pasti del
// generatore. Ogni riga: nome (con i suggerimenti del catalogo), quantita' per
// persona, unita', dispensa. Se il nome e' gia' nel catalogo, unita' e
// dispensa si compilano da sole e si bloccano: e' l'unita' unica a permettere
// di sommare. Se non c'e', la riga diventa "nuovo ingrediente" e si scelgono.

function disegnaEditorIngredienti(contenitore, righe = []) {
    contenitore.innerHTML = `
        <div class="righe-ingredienti"></div>
        <button type="button" class="btn-neutro btn-piccolo" data-azione="aggiungi">+ ingrediente</button>`;
    contenitore.querySelector("[data-azione=aggiungi]").onclick = () => aggiungiRigaIngrediente(contenitore);
    for (const riga of righe) aggiungiRigaIngrediente(contenitore, riga);
    if (!righe.length) aggiungiRigaIngrediente(contenitore);
}

function aggiungiRigaIngrediente(contenitore, valori = null) {
    const riga = document.createElement("div");
    riga.className = "riga-ingrediente";
    riga.innerHTML = `
        <input type="text" data-campo="nome" list="catalogo-ingredienti" placeholder="Ingrediente" autocomplete="off">
        <input type="number" data-campo="quantita" min="0" step="any" placeholder="q.tà" title="Quantità per una persona">
        <select data-campo="unita">${UNITA.map(u => `<option value="${u}">${u}</option>`).join("")}</select>
        <label class="spunta" title="Sale, olio, spezie: in lista senza quantità"><input type="checkbox" data-campo="dispensa"> dispensa</label>
        <button type="button" class="btn-errore btn-piccolo" title="Togli">✕</button>
        <div class="stato-ingrediente"></div>`;
    riga.querySelector("button").onclick = () => riga.remove();
    const nome = riga.querySelector("[data-campo=nome]");
    nome.addEventListener("input", () => aggiornaRigaIngrediente(riga));
    if (valori) {
        nome.value = valori.nome;
        riga.querySelector("[data-campo=quantita]").value = valori.quantita ?? "";
        riga.querySelector("[data-campo=unita]").value = valori.unita;
        riga.querySelector("[data-campo=dispensa]").checked = Boolean(valori.dispensa);
    }
    contenitore.querySelector(".righe-ingredienti").appendChild(riga);
    aggiornaRigaIngrediente(riga);
    if (!valori) nome.focus();
}

function aggiornaRigaIngrediente(riga) {
    const nome = riga.querySelector("[data-campo=nome]").value;
    const unita = riga.querySelector("[data-campo=unita]");
    const dispensa = riga.querySelector("[data-campo=dispensa]");
    const stato = riga.querySelector(".stato-ingrediente");
    const voce = nome.trim() ? voceDelCatalogo(nome) : null;
    riga.classList.remove("in-errore");
    unita.disabled = Boolean(voce);
    dispensa.disabled = Boolean(voce);
    if (voce) {
        unita.value = voce.unita;
        dispensa.checked = voce.dispensa;
        stato.textContent = "✓ dal catalogo";
        stato.className = "stato-ingrediente esistente";
    } else {
        stato.textContent = nome.trim() ? "✨ nuovo ingrediente: scegli l'unità" : "";
        stato.className = "stato-ingrediente nuovo";
    }
}

// Legge le righe compilate (quelle senza nome si ignorano). Restituisce le
// righe da inviare e gli elementi DOM corrispondenti, per riportarci sopra
// gli errori del server, che usa gli indici delle righe inviate.
function leggiEditorIngredienti(contenitore) {
    const elementi = [...contenitore.querySelectorAll(".riga-ingrediente")]
        .filter(r => r.querySelector("[data-campo=nome]").value.trim());
    const righe = elementi.map(r => {
        const quantita = r.querySelector("[data-campo=quantita]").value;
        return {
            nome: r.querySelector("[data-campo=nome]").value.trim(),
            quantita: quantita === "" ? null : Number(quantita),
            unita: r.querySelector("[data-campo=unita]").value,
            dispensa: r.querySelector("[data-campo=dispensa]").checked,
        };
    });
    return { righe, elementi };
}

// Cio' che sta scritto in un modulo, per sapere se l'utente l'ha cambiato: i
// campi e, dall'editor, le sole righe ingrediente compilate.
function statoDelModulo(modulo, editor = null) {
    const campi = [...modulo.querySelectorAll("input, select")]
        .filter(c => !c.closest(".riga-ingrediente"))
        .map(c => c.type === "checkbox" ? c.checked : c.value);
    return JSON.stringify([campi, editor ? leggiEditorIngredienti(editor).righe : []]);
}

// Per le righe rilette da una bozza, prima di ridisegnarle.
function righeRicettaValide(righe) {
    return Array.isArray(righe) && righe.every(r => typeof r?.nome === "string");
}

// Controllo immediato nel browser; il server lo ripete comunque.
function problemaIngredienti(righe) {
    const visti = new Set();
    for (const riga of righe) {
        const chiave = chiaveIngrediente(riga.nome);
        if (visti.has(chiave)) return `"${riga.nome}" compare due volte`;
        visti.add(chiave);
        if (!riga.dispensa && !(riga.quantita > 0)) return `manca la quantità di "${riga.nome}"`;
    }
    return null;
}

function segnaRigheIngredienti(elementi, indici) {
    for (const i of indici) if (elementi[i]) elementi[i].classList.add("in-errore");
}

// Dagli errori del server, gli indici delle righe di ricetta sbagliate:
// 409 -> detail.ingredienti; 422 -> loc [..., "ingredienti", indice, ...].
async function erroriRicetta(risposta) {
    const corpo = await risposta.json().catch(() => ({}));
    if (corpo.detail && Array.isArray(corpo.detail.ingredienti)) {
        return { messaggio: corpo.detail.messaggio, indici: corpo.detail.ingredienti };
    }
    if (Array.isArray(corpo.detail)) {
        const indici = [];
        for (const errore of corpo.detail) {
            const posizione = errore.loc.indexOf("ingredienti");
            if (posizione !== -1 && Number.isInteger(errore.loc[posizione + 1])) indici.push(errore.loc[posizione + 1]);
        }
        return { messaggio: corpo.detail.map(e => e.msg.replace(/^Value error, /, "")).join("; "), indici };
    }
    if (corpo.detail && corpo.detail.messaggio) return { messaggio: corpo.detail.messaggio, indici: [] };
    return { messaggio: typeof corpo.detail === "string" ? corpo.detail : `Errore ${risposta.status}`, indici: [] };
}

// --- Lista della spesa -----------------------------------------------------------

function testoListaSpesa(lista) {
    const righe = [`Lista della spesa - settimana dal ${descriviData(dataDaIso(lista.data_inizio))}`, ""];
    for (const v of lista.comprare) righe.push(`- ${v.nome}: ${formattaQuantita(v.quantita, v.unita)}`);
    if (lista.dispensa.length) righe.push("", `Controlla in dispensa: ${lista.dispensa.join(", ")}`);
    if (lista.senza_ingredienti.length) {
        righe.push("", "Senza ingredienti (da aggiungere a mano):");
        for (const v of lista.senza_ingredienti) righe.push(`- ${v.nome} (${v.porzioni} porzioni)`);
    }
    return righe.join("\n");
}

function sezioneLista(titolo, voci) {
    if (!voci.length) return "";
    return `<h4>${titolo}</h4><ul>${voci.join("")}</ul>`;
}

// --- Finestre -----------------------------------------------------------------

// <dialog> creato al primo uso e poi riusato (stile .finestra in comune.css).
function finestra(id) {
    let dialogo = document.getElementById(id);
    if (!dialogo) {
        dialogo = document.createElement("dialog");
        dialogo.id = id;
        dialogo.className = "finestra";
        document.body.appendChild(dialogo);
    }
    return dialogo;
}

// Testata con titolo e X: resta in vista mentre il contenuto scorre.
// titoloHtml deve essere gia' sicuro (passato da escapeHtml dove serve).
function testataFinestra(titoloHtml) {
    return `<div class="testata-finestra"><h3>${titoloHtml}</h3>
        <button type="button" class="chiudi-x" title="Chiudi" aria-label="Chiudi"
                onclick="this.closest('dialog').close()">✕</button></div>`;
}

// Ogni testo dal database passa da escapeHtml().
function mostraListaSpesa(lista) {
    const dialogo = finestra("dialogo-lista");
    const creata = new Date(lista.creata_il).toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" });
    const comprare = lista.comprare.map(v =>
        `<li><span>${escapeHtml(v.nome)}</span><strong>${escapeHtml(formattaQuantita(v.quantita, v.unita))}</strong></li>`);
    const dispensa = lista.dispensa.map(n => `<li><span>${escapeHtml(n)}</span></li>`);
    const senza = lista.senza_ingredienti.map(v =>
        `<li><span>${escapeHtml(v.nome)}</span><span>${Number(v.porzioni)} porzioni</span></li>`);
    const vuota = !comprare.length && !dispensa.length && !senza.length;

    dialogo.innerHTML = `${testataFinestra("🛒 Lista della spesa")}
        <div class="corpo-finestra">
            <p class="sottotitolo">Settimana dal ${escapeHtml(descriviData(dataDaIso(lista.data_inizio)))} · creata il ${escapeHtml(creata)}</p>
            ${vuota ? `<p>La lista è vuota: nessun pasto ha persone a tavola.</p>` : ""}
            ${sezioneLista("Da comprare", comprare)}
            ${sezioneLista("Controlla in dispensa", dispensa)}
            ${sezioneLista("Pasti senza ingredienti (da aggiungere a mano)", senza)}
            <div class="bottoni">
                <button class="btn-neutro" data-azione="copia">📋 Copia</button>
            </div>
        </div>`;
    dialogo.querySelector("[data-azione=copia]").onclick = async () => {
        try {
            await navigator.clipboard.writeText(testoListaSpesa(lista));
            mostraMessaggio("Lista copiata negli appunti.");
        } catch (errore) {
            // Gli appunti richiedono HTTPS (o localhost) e il permesso del browser.
            console.error(errore);
            mostraMessaggio("Il browser non permette di copiare: seleziona il testo a mano.", "errore");
        }
    };
    dialogo.showModal();
}

// --- Interfaccia -------------------------------------------------------------

// Barra di navigazione unica: aggiungere una pagina significa toccare solo qui.
const PAGINE = [
    { href: "index.html", testo: "🏠 Generatore Menu" },
    { href: "piatti.html", testo: "🍲 Gestione Piatti" },
    { href: "ingredienti.html", testo: "🥕 Ingredienti" },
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
