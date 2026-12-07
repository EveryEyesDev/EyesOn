# Architettura

[English](architecture.md)

EyesOn è un gestionale web per un'azienda che affitta postazioni nei centri
commerciali e le subaffitta a operatori del retail: chioschi, spazi
temporanei e mercatini di Natale. L'azienda compra spazio dalle proprietà
dei centri e lo rivende agli operatori a settimana, quindi la domanda che
conta ogni giorno è "quanto margine fa ogni centro, e chi deve ancora
pagare?".

L'applicazione risponde leggendo le fatture da Fatture in Cloud (il servizio
di fatturazione che l'azienda usa già), attribuendo ogni riga di fattura a
un centro commerciale e mettendo accanto a quei numeri contratti, proforma,
pagamenti bancari e costi fissi.

## Il quadro generale

```mermaid
flowchart LR
    browser["Browser / PWA installata"]
    subgraph web["apps/web (Next.js 16)"]
        ui["Server component<br/>e moduli lato client"]
        proxy["proxy.ts<br/>nonce CSP, controllo login"]
        rewrite["rewrite /api/*"]
    end
    subgraph core["services/core (FastAPI)"]
        api["Router per modulo"]
        domain["Servizi di dominio<br/>attribuzione, banca, proforma..."]
        orm["SQLAlchemy 2"]
    end
    db[("PostgreSQL 17")]
    fic["Fatture in Cloud"]
    ys["YouSign"]
    resend["Resend"]
    push["Servizi push dei browser"]

    browser -- "stessa origine, cookie di sessione" --> proxy
    proxy --> ui
    ui -- "server a server" --> api
    browser -- "/api/*" --> rewrite --> api
    api --> domain --> orm --> db
    domain -- "OAuth2, lettura + solo proforma" --> fic
    domain -- "richieste di firma" --> ys
    ys -- "webhook firmati" --> api
    domain -- "email di sollecito" --> resend
    domain -- "Web Push (VAPID)" --> push
```

Due regole guidano tutto il resto (ADR-0001):

1. **Il backend Python è l'unico proprietario dei dati.** Tiene lo schema
   (modelli SQLAlchemy, migrazioni Alembic), le regole di business e tutte
   le integrazioni. Next.js non apre mai una connessione al database.
2. **Il browser parla sempre con una sola origine.** Next.js inoltra
   `/api/*` a FastAPI, così il cookie di sessione resta `HttpOnly` su un
   solo dominio e il backend non ha bisogno di CORS.

## Struttura del repository

```
.
├── apps/web/                 frontend Next.js (App Router, React 19, Tailwind 4)
│   ├── src/app/              rotte; (protetta)/ è il gruppo dietro login
│   ├── src/components/       UI condivisa: grafici, menu a tendina, modelli...
│   ├── src/lib/              client API, sessione, formattazione, tipi
│   └── src/proxy.ts          CSP con nonce a ogni richiesta, redirect al login
├── services/core/            backend FastAPI
│   ├── app/                  un pacchetto per modulo di business
│   ├── migrations/           Alembic, una sola migrazione iniziale
│   └── tests/                pytest su un PostgreSQL vero
├── deploy/                   produzione: compose, Caddy, script di aggiornamento, timer
├── docs/                     questa documentazione e le ADR
└── compose.yaml              PostgreSQL locale per lo sviluppo
```

### Moduli del backend

Ogni pacchetto in `services/core/app/` ha la stessa forma: `models.py`
(SQLAlchemy), `schemas.py` quando l'API ha bisogno di modelli espliciti in
ingresso e in uscita (Pydantic), `routes.py` (router FastAPI, sottile) e un
`service.py` o pochi moduli mirati con le regole vere e proprie.

| Pacchetto | Cosa fa |
|---|---|
| `auth` | Utenti, ruoli, sessioni lato server, TOTP, accesso con QR, amministrazione |
| `fic` | Client OAuth di Fatture in Cloud e import annuale |
| `attribution` | Lettura delle righe, attribuzione ai centri, dashboard, proiezioni, merceologie e postazioni |
| `contracts` | Centri commerciali, contratti, modelli, PDF del contratto |
| `proforma` | Proforma generati dai contratti ed emessi su FIC |
| `signature` | Richieste di firma e webhook di YouSign |
| `bank` | Lettura dell'estratto conto, riconciliazione, pagamenti da incassare e da fare |
| `costs` | Costi fissi dell'azienda, import di buste paga e F24 in PDF |
| `dunning` | Solleciti di pagamento via email, a mano e automatici |
| `notifications` | Iscrizioni Web Push e avvisi giornalieri |
| `reminders` | Promemoria dello staff e calendario delle scadenze |
| `audit.py` | Registro delle azioni sensibili, solo in aggiunta |
| `demo.py`, `demo_world.py` | Dati dimostrativi che si caricano e si tolgono |

### Frontend

Il frontend è fatto per lo più di server component: una pagina chiama il
backend dal server Next.js con il cookie dell'utente (`src/lib/session.ts`),
genera l'HTML e manda al browser pochissimo JavaScript. I client component
ci sono dove serve vera interazione (moduli, menu a tendina, lettore del QR,
fumetti dei grafici).

I grafici sono SVG generati sul server, senza librerie: la CSP vieta gli
stili inline, mentre attributi SVG come `width` sono permessi, quindi una
barra è semplicemente un `<rect>`.

## Il ciclo di una richiesta

Il caricamento di una pagina, per esempio la dashboard:

1. Il browser chiede `GET /` sul dominio dell'applicazione.
2. `proxy.ts` controlla che ci sia un cookie di sessione (altrimenti
   rimanda a `/login`), genera un nonce e imposta la Content-Security-Policy.
3. La pagina chiama `requireUser()`, che chiede al backend
   `GET /api/auth/me` da server a server, girandogli il cookie. Il
   risultato resta in cache per il resto della richiesta.
4. La pagina legge i suoi dati (`/api/dashboard?...`) allo stesso modo e
   genera l'HTML.

Una modifica, per esempio l'abbinamento di un movimento bancario:

1. Un client component chiama `fetch("/api/bank/movements/42/link")`.
2. Next.js la inoltra al backend. Il browser ha messo da solo l'header
   `Origin`; il backend rifiuta ogni richiesta che modifica dati se
   l'`Origin` non è in `ALLOWED_ORIGINS`.
3. Il router recupera la sessione, controlla il ruolo, valida il corpo con
   Pydantic e chiama il servizio, che scrive in una sola transazione e
   registra una riga nel registro delle azioni.

## Il dominio in breve

Il vocabolario resta italiano nel codice e nel database (ADR-0018), perché è
la lingua delle fatture e delle persone che usano l'applicazione:

| Termine | Significato |
|---|---|
| centro (commerciale) | Un centro commerciale, riconosciuto nelle fatture tramite parole chiave |
| operatore | Un commerciante che affitta una postazione dall'azienda |
| postazione | Chi, dove, con quale insegna, per quanto tempo |
| fisso / temporaneo / mercatino | Contratto di almeno un anno / sotto l'anno / mercatino di Natale |
| merceologia | Il settore merceologico dell'operatore |
| spese generali | Costi che non appartengono a nessun centro |
| proforma | Fattura proforma; l'unico documento che EyesOn scrive su FIC |
| estratto conto | Movimenti della banca |
| sollecito | Richiesta di pagamento |

Il **margine** è vendite meno acquisti attribuiti a un centro in un periodo.
L'**utile** è il margine meno i costi fissi dell'azienda. Entrambi si
possono confrontare con qualsiasi altro periodo, e le proiezioni li
estendono alla fine dell'anno usando contratti e fatture della stagione
(ADR-0021).

## Il modello dei dati, in breve

- `documents` e `document_lines` rispecchiano quanto importato da FIC; gli
  importi sono `NUMERIC(14,2)` nel database e `Decimal` in Python
  (ADR-0008).
- `line_allocations` dice come ogni riga si divide tra i centri. Si
  ricalcola da documenti e regole, quindi si può sempre ricostruire e
  confrontare tra due ambienti con un'impronta (ADR-0007).
- `contracts`, `contract_periods`, `proformas` e `bank_movements` coprono
  la parte operativa; un proforma può essere pagato da più movimenti.
- `sessions` conserva solo lo SHA-256 del token di sessione; i segreti TOTP
  e i token OAuth sono cifrati con Fernet (ADR-0019).
- `audit_log` per l'applicazione si può solo allungare (ADR-0020).

## Controlli di qualità

Ogni pull request esegue (ADR-0017): ruff e pytest (295 test su un
PostgreSQL vero), `alembic check` per accorgersi di migrazioni mancanti,
ESLint, `tsc`, la build di produzione, `pip-audit`, `npm audit`, gitleaks su
tutta la storia e Semgrep con le regole OWASP. Le immagini Docker si
costruiscono su ogni PR e si pubblicano solo da `main`.

## Per approfondire

- [Sicurezza](security.it.md): modello delle minacce e confronto con la OWASP Top 10.
- [Integrazioni](integrations.it.md): Fatture in Cloud, YouSign, Resend, Web Push.
- [Deploy](deployment.it.md): dove gira l'istanza reale e come si aggiorna.
- [Decisioni architetturali](adr/README.md) (in inglese).
