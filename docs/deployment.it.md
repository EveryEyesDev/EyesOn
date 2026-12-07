# Deploy

[English](deployment.md)

Questa pagina descrive come gira in produzione l'istanza reale di EyesOn,
perché si è arrivati a questa configurazione e come riprodurla. I domini
sono sostituiti da `example.com`.

## Dove gira oggi

```mermaid
flowchart LR
    user["Utenti<br/>(browser / PWA)"]
    subgraph vps["VPS, AWS Lightsail Francoforte, 2 GB"]
        caddy["Caddy<br/>TLS, instradamento"]
        web["web<br/>Next.js standalone"]
        core["core<br/>FastAPI + uvicorn"]
        timers["timer systemd<br/>aggiornamento ogni 5 min<br/>notifiche alle 8:00"]
    end
    neon[("Neon PostgreSQL 17<br/>Francoforte")]
    ghcr["ghcr.io<br/>immagini"]
    gh["GitHub Actions"]

    user -- "https://example.com" --> caddy
    user -. "https://api.example.com" .-> caddy
    caddy --> web
    caddy --> core
    web -- "https://api.example.com/api/*" --> caddy
    core -- "TLS" --> neon
    gh -- "push su main" --> ghcr
    timers -- "pull" --> ghcr
```

- **Un piccolo VPS** (Lightsail, 2 GB di RAM, Francoforte) esegue tre
  container con Docker Compose: Caddy, il frontend Next.js e il backend
  FastAPI.
- **Caddy** gestisce il TLS con certificati Let's Encrypt che rinnova da
  solo, manda `example.com` a Next.js, reindirizza `www` ed espone solo
  `/api/*` su `api.example.com`; tutto il resto lì risponde 404.
- **Il database è un PostgreSQL gestito su Neon**, nella stessa regione. Il
  server non contiene nessun dato, solo la configurazione in un `.env`
  leggibile solo da root. Perdere il server vuol dire ricrearlo, non
  ripristinarlo.
- **Firewall**: aperte solo le porte 80 e 443. Nessuna porta SSH esposta su
  internet; l'amministrazione passa dalla console web del fornitore.

Costo: circa 12 USD al mese per il VPS, Neon nel piano gratuito (pochi
dollari al mese nel piano a pagamento se serve una cronologia di
ripristino più lunga).

## Come ci si è arrivati

La prima versione divideva lo stack come suggerisce la maggior parte dei
tutorial su Next.js:

1. **Frontend su Vercel, backend su un VPS, database su Neon.** Vercel dava
   gratis le anteprime dei deploy, e il backend aveva comunque bisogno di un
   processo sempre acceso (un import di fatture può durare minuti, più di
   quanto può girare una funzione serverless).
2. **Cambio di regione.** Il VPS era partito a Stoccolma per com'era
   impostato l'account cloud, mentre Neon in UE offre solo Francoforte e
   Londra. Ogni query pagava circa 50 ms di andata e ritorno e una pagina ne
   fa decine. Spostare il VPS (e le funzioni di Vercel) a Francoforte ha
   portato l'endpoint di stato da circa 170 ms a 85 ms, misurati
   dall'Italia. Ricostruire il server ha richiesto pochi minuti, perché non
   contiene dati.
3. **Vercel ha messo in pausa il progetto.** Nel piano gratuito Vercel
   misura il tempo di CPU delle funzioni lato server, e in questa
   applicazione ogni pagina e ogni chiamata `/api` passa dal server di
   Next.js. L'uso normale ha superato la quota mensile e il deploy è stato
   disattivato fino al ciclo successivo, mentre backend e database
   funzionavano.

Le possibilità a quel punto:

| Opzione | Costo mensile | Perché no / perché sì |
|---|---|---|
| Vercel Pro | circa 20 USD in più del VPS | sblocca subito, ma è la più cara e il calcolo resta a consumo |
| Railway | simile, a consumo | un'altra piattaforma da imparare, IP non fisso, cron in UTC, più configurazione da cambiare |
| Un VPS più economico (es. Hetzner) | più basso | vorrebbe dire migrare anche il backend; possibile più avanti, niente lega la configurazione ad AWS |
| **Next.js sul VPS esistente** | 0 in più | scelta: il calcolo è già pagato, stessa pipeline di deploy del backend |

Il frontend ora gira come build "standalone" di Next.js in un container suo,
con un limite di 768 MB di memoria, così un processo fuori controllo fa
ripartire il container e non la macchina. Chiama ancora il backend dal suo
dominio pubblico, esattamente come faceva da Vercel, quindi la
configurazione del backend (host e origini consentiti) non è cambiata.

Un dettaglio che ha pesato sui costi: il controllo di salute di Docker
chiamava `/api/health`, che interroga il database. Ogni 30 secondi, questo
impediva a Neon di spegnersi (circa 180 ore di calcolo al mese contro le 100
del piano gratuito). Ora il controllo del container chiama
`/api/health/live`, che non tocca il database; le migrazioni che partono a
ogni avvio dimostrano già che il database risponde.

## La pipeline

```
pull request ──► CI: test, lint, tipi, audit, gitleaks, Semgrep
                 └─► build delle due immagini Docker (non pubblicate)

merge su main ─► stessi controlli ─► immagini su ghcr.io (tag main + sha)

ogni 5 min ────► server: deploy/update.sh
                 ├─ git pull (compose, Caddyfile, regola di riavvio)
                 ├─ docker compose pull core / web
                 ├─ immagine nuova? import da FIC in corso? ─► si aspetta il giro dopo
                 ├─ docker compose up --wait (3 min)
                 └─ non risponde? ─► si rimette l'immagine precedente, la nuova
                                     viene segnata come scartata
```

**Il server scarica, nessuno spinge** (ADR-0015). GitHub non si collega mai
al server: non c'è nessuna chiave di deploy su GitHub e nessuna porta SSH da
raggiungere. Il server legge il repository con una deploy key in sola
lettura e scarica le immagini con un token che può solo `read:packages`.

**Le migrazioni partono all'avvio del container**, prima di uvicorn. Se una
fallisce il container non diventa mai sano, lo script di aggiornamento torna
all'immagine precedente e segna quella difettosa in `discarded-<servizio>`,
così il timer non continua a riprovarla finché non ne esce una più nuova.

**Gli import non vengono interrotti.** Un import da Fatture in Cloud di un
anno intero può durare qualche minuto. `update.sh` lo chiede al backend in
esecuzione (`python -m app.cli import-running`) e rimanda il riavvio se un
import è in corso. All'avvio il backend chiude gli import rimasti "in corso"
per un crash, così se ne può lanciare subito un altro.

**Lo script sopravvive al proprio aggiornamento.** Tutto `update.sh` sta in
una funzione `main()` chiamata all'ultima riga, perché `git pull` può
riscrivere il file mentre la shell lo sta eseguendo.

**Aggiornamenti del sistema operativo.** `unattended-upgrades` installa ogni
giorno gli aggiornamenti di sicurezza; quando uno richiede un riavvio
(`/var/run/reboot-required`), il server si riavvia alle 3:30, quando nessuno
usa l'applicazione. Docker rimette su i container da solo
(`restart: unless-stopped`).

## Container blindati

Entrambi i container dell'applicazione girano con:

- un utente non root (`uid 10001`);
- `read_only: true` e un `tmpfs` solo dove serve scrivere (`/tmp`, la cache
  di Next.js);
- `cap_drop: [ALL]` e `no-new-privileges`;
- nessuna porta pubblicata: solo Caddy pubblica 80/443, gli altri si
  raggiungono sulla rete interna di Docker.

Le immagini sono multi-stage: quella finale del backend contiene il
virtualenv e il codice, non uv né gli strumenti di build; quella del
frontend contiene il server standalone e i file statici, non i sorgenti né
`node_modules`.

## Preparare un server nuovo

1. Crea un VPS Ubuntu, apri solo 80 e 443, punta il DNS di
   `api.example.com` sul server.
2. Da root: clona il repository in `/opt/eyeson/repo` con una deploy key in
   sola lettura, poi lancia `sh /opt/eyeson/repo/deploy/setup.sh`. Installa
   Docker, la regola di riavvio, i timer systemd, e crea il `.env` da
   `deploy/env.production.example` con una `ENCRYPTION_KEY` nuova.
3. Fai il login di Docker su `ghcr.io` con un token che ha solo
   `read:packages`.
4. Completa `/opt/eyeson/.env`: `DATABASE_URL` (stringa di connessione di
   Neon con `postgresql+psycopg://` e `sslmode=require`), domini, chiavi
   delle integrazioni. Tieni una copia di `ENCRYPTION_KEY` in un gestore di
   password: senza, i segreti cifrati non si possono più leggere.
5. `docker compose up -d`, poi crea il primo admin:
   `docker compose exec core python -m app.cli create-admin --email ... --name ...`.
6. Quando il DNS di `example.com` punta al server, imposta `WEB_DOMAIN` e
   `COMPOSE_PROFILES=web`; Caddy chiede il certificato da solo.

## Alternativa: Vercel per il frontend

Niente nel codice dipende da dove gira il frontend. Per usare Vercel,
importa `apps/web` come progetto, imposta `BACKEND_URL` sull'indirizzo
pubblico del backend e lascia vuoto `COMPOSE_PROFILES` sul server.
`vercel.json` fissa le funzioni a Francoforte, accanto al database.
