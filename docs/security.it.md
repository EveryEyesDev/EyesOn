# Sicurezza

[English](security.md)

EyesOn gestisce fatture, contratti, movimenti bancari e dati delle buste
paga di una piccola azienda. Gli utenti sono pochi dipendenti, non c'è
registrazione libera, e le cose più preziose per un attaccante sono i dati
economici e la possibilità di emettere documenti sull'account di
fatturazione dell'azienda. Il progetto usa come lista di controllo la OWASP
Top 10 (2025), la OWASP API Security Top 10 e ASVS livello 2, e ogni
funzionalità è stata verificata su queste prima del merge.

## Il modello delle minacce in una pagina

| Cosa si protegge | Minacce principali | Dove se ne occupa |
|---|---|---|
| Account degli utenti | credential stuffing, forza bruta, furto di sessione | Argon2id, blocco per account, sessioni lato server, TOTP opzionale |
| Dati economici | controllo degli accessi, IDOR, injection | ruolo controllato su ogni endpoint, solo ORM, id tipizzati |
| Account di Fatture in Cloud | emissione di una fattura vera, per errore o di proposito | client che scrive solo proforma, permessi OAuth minimi (ADR-0006) |
| Segreti delle integrazioni | fuga dal repository, dal database o dai log | solo nel `.env`, Fernet a riposo, gitleaks, errori di validazione senza valori |
| Il server | supply chain, fuga dal container, porte aperte | dipendenze bloccate, quarantena di 7 giorni, container non root in sola lettura, deploy "tirato" |

## Autenticazione e sessioni (ADR-0003)

- **Password** con hash Argon2id. Almeno 12 caratteri, nessun obbligo di
  maiuscole o simboli, come suggeriscono NIST e ASVS. Email inesistente e
  password sbagliata danno lo stesso messaggio e impiegano lo stesso tempo:
  se l'utente non esiste si verifica comunque un hash fittizio.
- **Blocco** dopo 5 errori per 15 minuti, per account: distribuire i
  tentativi su tanti IP non serve.
- **Verifica in due passaggi** con TOTP (qualsiasi app di autenticazione).
  Si accetta un passo prima e uno dopo per gli orologi sfasati, e ogni
  codice vale una volta sola. `TWO_FACTOR_REQUIRED` e
  `PASSWORD_CHANGE_REQUIRED` accendono i due controlli; il modello di
  produzione li accende entrambi.
- **Le sessioni stanno in PostgreSQL**, non in un JWT. Il browser riceve un
  token casuale in un cookie `__Host-` `HttpOnly`, `Secure` e
  `SameSite=Strict`; il database ne conserva solo lo SHA-256. Logout,
  utente disattivato o password cambiata cancellano le righe, quindi
  l'accesso finisce subito. Il token cambia dopo il secondo fattore
  (session fixation). Durate: 5 minuti tra password e codice, 2 ore di
  inattività, 12 ore al massimo; 30 giorni (7 di inattività) su un
  dispositivo che l'utente ha scelto di ricordare.
- **Accesso con QR**: un computer mostra un QR valido 2 minuti e una volta
  sola; un telefono già dentro lo inquadra, vede quale browser, sistema e IP
  sta chiedendo, e approva. Il QR contiene un codice opaco, mai un token.
- **Niente recupero password via email.** Aggiungerebbe un servizio di posta
  e un link che funziona come una chiave. L'admin assegna una password
  provvisoria, e il reset resta nel registro delle azioni.

## Controllo degli accessi

Tre ruoli (ADR-0004): `admin`, `amministrazione` e `operatore`. Ogni router
dipende da `require_role(...)`; nascondere un pulsante nell'interfaccia non
è mai la protezione. Solo quattro endpoint sono pubblici, per scelta: login,
health, ritorno dall'OAuth di Fatture in Cloud (protetto da uno `state`
monouso) e webhook di YouSign (protetto da una firma HMAC). Gli id presi
dagli indirizzi delle pagine sono controllati come numeri prima di arrivare
al backend, e ogni modulo ha test che chiamano i suoi endpoint con il ruolo
sbagliato.

## CSRF, CORS e browser

- Cookie `SameSite=Strict` più un **controllo dell'Origin**: il backend
  rifiuta ogni `POST`, `PUT`, `PATCH` o `DELETE` il cui header `Origin` non
  sia in `ALLOWED_ORIGINS`. I browser mettono `Origin` da soli e un altro
  sito non può falsificarlo. Fa eccezione solo `/api/webhooks/`, perché lo
  chiama un server.
- Niente CORS: il frontend inoltra `/api/*`, quindi è tutto sulla stessa
  origine.
- **Content-Security-Policy con nonce a ogni richiesta** (ADR-0005),
  costruita in `apps/web/src/proxy.ts`:
  `script-src 'self' 'nonce-…' 'strict-dynamic'`, niente `unsafe-inline`
  per script e stili in produzione, `frame-ancestors 'none'`,
  `object-src 'none'`, `form-action 'self'`. Ogni pagina viene generata alla
  richiesta, così può portare il nonce.
- HSTS per due anni con i sottodomini, `nosniff`, una `Referrer-Policy`
  restrittiva e una `Permissions-Policy` che spegne tutto tranne la
  fotocamera per l'applicazione stessa (lettura del QR).
- I moduli con password usano `method="post"` e tengono il pulsante
  disattivato finché la pagina non è pronta, così un invio troppo rapido non
  può mai mettere una password in un indirizzo.

## Input, output e injection

- Tutte le query passano da SQLAlchemy; nessun SQL costruito con le
  stringhe.
- Pydantic valida ogni corpo di richiesta. Gli errori di validazione dicono
  quale campo è sbagliato e perché, ma **non ripetono mai il valore
  inviato**: di default FastAPI rimanderebbe indietro una password
  rifiutata.
- Nei modelli di contratti, proforma ed email i segnaposto `[Segnaposto]` si
  sostituiscono con un semplice replace. Niente `str.format`, niente motori
  di template che possano valutare espressioni.
- L'editor dei campi costruisce il DOM con `createElement` e `textContent`,
  mai `innerHTML`. React fa l'escape di tutto il resto e non c'è nessun
  `dangerouslySetInnerHTML`.
- L'XML delle fatture elettroniche si legge senza espandere le entità, e gli
  indirizzi degli allegati si controllano su una lista prima di scaricarli.
- Il corpo di ogni richiesta ha un tetto di 8 MB contato mentre arriva,
  anche per le richieste "a pezzi" senza `Content-Length`
  (`app/limits.py`).

## SSRF

Gli indirizzi delle iscrizioni push arrivano dal browser. Il backend accetta
solo indirizzi `https` sui servizi push conosciuti (Google, Mozilla, Apple,
Microsoft), senza porte diverse, senza credenziali e senza redirect, e
ricontrolla al momento dell'invio. Altrimenti un utente potrebbe far
chiamare al server indirizzi interni, come i metadati del cloud.

## Segreti e dati a riposo (ADR-0019)

- I segreti stanno nel `.env` di ogni ambiente, mai nel repository.
  gitleaks gira come hook di pre-commit e su tutta la storia Git in CI.
- I segreti TOTP e i token OAuth di Fatture in Cloud sono cifrati con
  Fernet usando `ENCRYPTION_KEY`, che non sta nel database.
- Lo `state` OAuth è salvato come hash, dura 10 minuti e vale una volta.
- I codici fiscali letti dalle buste paga non restano in chiaro.
- I log non contengono mai password, codici, token o cookie; il registro
  delle richieste di Caddy toglie gli header `Cookie` e `Set-Cookie`.

## Difese nella logica di business

Alcuni dei controlli più importanti non riguardano lo stack web:

- **EyesOn non può creare una fattura su Fatture in Cloud.** Il client
  rifiuta qualsiasi tipo di documento diverso dal proforma prima di toccare
  la rete, e i permessi OAuth consentono di scrivere solo proforma. Una
  fattura vera andrebbe al Sistema di Interscambio e non si potrebbe
  cancellare.
- L'abbinamento automatico dei pagamenti avviene solo quando non c'è
  ambiguità: stesso importo su due proforma senza un nome nella causale
  vuol dire nessun abbinamento, mai un tentativo (ADR-0009).
- Un contratto inviato alla firma è bloccato; lo sbloccano solo il webhook
  di firma o un annullamento.
- I solleciti automatici si fermano se l'estratto conto è vecchio di
  qualche giorno, così non si sollecita mai chi ha già pagato (ADR-0011).

## Registro delle azioni (ADR-0020)

Accessi riusciti e falliti, blocchi, cambi di ruolo, utenti creati e
cancellati, sincronizzazioni con FIC, proforma, firme, abbinamenti bancari e
solleciti vengono scritti in `audit_log` con chi, quando e cosa, mai
segreti. Svuotare il registro richiede la password dell'admin e lascia una
riga con chi l'ha fatto.

## Supply chain e CI (ADR-0017)

- Dipendenze bloccate (`uv.lock`, `package-lock.json`); `uv sync --locked`
  e `npm ci` in CI e nelle build Docker.
- uv ignora le versioni pubblicate da meno di 7 giorni e Dependabot ha la
  stessa attesa: la maggior parte dei pacchetti compromessi viene ritirata
  prima.
- Le GitHub Actions sono fissate allo SHA del commit; il token del workflow
  è in sola lettura e solo i job delle immagini hanno `packages: write`.
- `pip-audit`, `npm audit --omit=dev`, Semgrep (`p/owasp-top-ten`, Python,
  TypeScript, Next.js) e le regole bandit di ruff bloccano il merge.
- I container girano con un utente non root, file system in sola lettura,
  tutte le capability tolte e `no-new-privileges`.
- Il deploy lo scarica il server; GitHub non ha nessuna chiave per entrarci
  e il server non ha nessuna porta SSH aperta verso internet (ADR-0015).

## Confronto con la OWASP Top 10 (2025)

| Rischio | Come lo affronta EyesOn |
|---|---|
| A01 Broken Access Control | Ruolo controllato su ogni router, quattro endpoint pubblici per scelta, test sui permessi per modulo, id numerici |
| A02 Security Misconfiguration | Documentazione API spenta in produzione, header di sicurezza stretti, `TrustedHostMiddleware`, errori di validazione senza l'input |
| A03 Software Supply Chain Failures | File di lock, quarantena di 7 giorni, action fissate per SHA, audit e gitleaks in CI |
| A04 Cryptographic Failures | Argon2id, token di sessione salvati come hash, Fernet per i segreti, solo HTTPS con HSTS |
| A05 Injection | Solo ORM, sostituzione sicura dei segnaposto, niente `innerHTML`, XML senza espansione delle entità |
| A06 Insecure Design | Client FIC che scrive solo proforma, niente tentativi nella riconciliazione, contratti bloccati durante la firma |
| A07 Authentication Failures | Blocco dell'account, TOTP opzionale con codici monouso, rotazione e scadenza delle sessioni, errori uniformi |
| A08 Software or Data Integrity Failures | Webhook verificati con HMAC, eventi ripetuti senza effetto, Origin controllato sulle scritture |
| A09 Logging and Alerting Failures | Registro delle azioni sensibili; notifica push sui dispositivi dell'utente a ogni nuovo accesso |
| A10 Mishandling of Exceptional Conditions | Import da FIC tutto o niente, errori esterni tradotti in 502 senza dettagli interni, limite al corpo delle richieste |

## Lacune note

Scritte di proposito, perché un documento di sicurezza che dice che non
manca niente non è credibile:

- **Nessun limite di richieste per IP.** Il blocco dell'account ferma i
  tentativi su un singolo account, ma una raffica lenta su tanti account non
  viene rallentata all'ingresso. Il modulo di rate limit di Caddy o una
  regola su una CDN sarebbero il passo successivo.
- **Nessun allarme esterno.** Blocchi e accessi falliti sono nel registro e
  l'utente riceve una notifica a ogni nuovo accesso, ma nessuno viene
  avvisato in automatico.
- **La verifica in due passaggi è opzionale** nel codice per rendere la demo
  facile da provare; in produzione va impostato `TWO_FACTOR_REQUIRED=true`,
  come fa il modello.
- **I backup** si affidano al ripristino a un momento preciso del
  PostgreSQL gestito; non c'è una copia indipendente fuori sede.

## Segnalare una vulnerabilità

Apri una security advisory privata su GitHub invece di una issue pubblica.
