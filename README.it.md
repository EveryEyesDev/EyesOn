# EyesOn

[English](README.md)

Gestionale web per un'azienda che affitta postazioni nei centri commerciali e
le subaffitta a operatori del retail. Importa le fatture da Fatture in Cloud,
calcola il margine di ogni centro commerciale e tiene insieme contratti,
proforma, firme elettroniche, pagamenti bancari, solleciti e costi fissi.

È la versione pubblica di un sistema che ho progettato e sviluppato per un
cliente reale, dove è in produzione. Nomi, cifre e marchio sono inventati;
codice, architettura e scelte sono quelli veri.

## Cosa fa

- **Margini per centro commerciale.** Ogni riga di fattura viene attribuita a
  un centro leggendone il testo, con regole che anche chi non è tecnico può
  leggere e correggere. Qualsiasi periodo si può confrontare con un altro.
- **Proiezioni di fine anno** a partire da quanto già fatturato, dai
  contratti in essere e dalla stagione di Natale.
- **Contratti** con prezzi settimanali, generati in PDF da modelli
  modificabili e firmati a distanza con YouSign.
- **Proforma** generati dai contratti ed emessi su Fatture in Cloud. Lì
  l'applicazione può scrivere solo proforma, per scelta di progetto.
- **Riconciliazione bancaria** dall'export CSV della banca, con regole di
  abbinamento che non tirano mai a indovinare quando due documenti potrebbero
  andare bene.
- **Solleciti di pagamento** via email, scritti a partire da modelli e
  inviati con Resend, a mano o in automatico.
- **Costi fissi**, compresi stipendi e tasse letti dai PDF di buste paga e
  F24, così l'utile è il margine meno il costo vero dell'azienda.
- **Installabile sul telefono** (PWA) con notifiche push, accesso dal
  computer inquadrando un QR con il telefono, ed elenchi che diventano schede
  sugli schermi piccoli.

## Tecnologie

| Livello | Tecnologia |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4 |
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2 |
| Database | PostgreSQL 17 |
| Autenticazione | Sessioni lato server, Argon2id, TOTP, accesso con QR |
| Integrazioni | Fatture in Cloud (OAuth2), YouSign, Resend, Web Push (VAPID) |
| Strumenti | uv, ruff, pytest, ESLint, pre-commit, gitleaks, Semgrep, Dependabot |
| Esecuzione | Docker, Caddy, timer systemd, GitHub Actions, ghcr.io |

## Architettura

```
Browser / PWA ──► Next.js (UI, nonce CSP, rewrite /api) ──► FastAPI ──► PostgreSQL
                                                               │
                          Fatture in Cloud, YouSign, Resend, Web Push
```

Il backend Python è l'unico proprietario dei dati; Next.js genera le pagine e
inoltra `/api/*`, così il browser vede un'unica origine e non tiene mai un
token. Approfondimento in [docs/architecture.it.md](docs/architecture.it.md).

## Avvio in locale

Servono Python 3.13 con [uv](https://docs.astral.sh/uv/), Node.js 24 e
PostgreSQL 17 (il `compose.yaml` incluso ne avvia uno con Docker).

```sh
docker compose up -d
```

Backend, da `services/core`:

```sh
cp .env.example .env
# metti una chiave in ENCRYPTION_KEY, il comando per generarla è nel file
uv sync
uv run alembic upgrade head
uv run python -m app.cli create-admin --email tu@example.com --name "Nome Cognome"
uv run python -m app.cli demo-load
uv run uvicorn app.main:create_app --factory --reload
```

Frontend, da `apps/web`:

```sh
cp .env.example .env.local
npm ci
npm run dev
```

Apri http://localhost:3000 ed entra con l'admin appena creato. `demo-load`
riempie un database vuoto con un'azienda inventata: sei centri commerciali,
una dozzina di operatori, quasi due anni di fatture, contratti, proforma e
costi fissi. `demo-statement estratto.csv` scrive un estratto conto da
caricare nella pagina Estratto conto, pensato per provare tutti i casi di
riconciliazione. `demo-remove` toglie tutto.

Fatture in Cloud, YouSign, Resend e le notifiche push restano spenti finché
le loro chiavi non sono nel `.env`; vedi
[docs/integrations.it.md](docs/integrations.it.md).

## Test e controlli

I test del backend girano su un PostgreSQL vero, con un database il cui nome
finisce in `_test` (altrimenti la suite si rifiuta di partire):

```sh
docker compose exec db createdb -U eyeson eyeson_test
cd services/core
TEST_DATABASE_URL=postgresql+psycopg://eyeson:eyeson_local@localhost:5432/eyeson_test uv run pytest
uv run ruff check . && uv run ruff format --check .
```

```sh
cd apps/web
npm run lint && npm run typecheck && npm run build
```

La CI ripete tutto questo su ogni pull request, più `alembic check`,
`pip-audit`, `npm audit`, gitleaks su tutta la storia e Semgrep con le regole
OWASP. Gli hook di pre-commit si installano con `pre-commit install`.

## Struttura del repository

```
apps/web/          frontend Next.js
services/core/     backend FastAPI, migrazioni e test
deploy/            compose di produzione, Caddyfile, script di aggiornamento, timer
docs/              architettura, sicurezza, integrazioni, deploy, ADR
```

## Sicurezza

Sessioni lato server in cookie `__Host-`, Argon2id, TOTP opzionale con codici
monouso, blocco dell'account dopo troppi errori, controllo dell'Origin su
ogni scrittura, Content-Security-Policy con nonce a ogni richiesta, segreti
cifrati nel database, registro delle azioni, iscrizioni push protette da
SSRF e un client di Fatture in Cloud che si rifiuta di creare qualsiasi cosa
che non sia un proforma. Il quadro completo, confrontato con la OWASP Top 10
e con le lacune note scritte nero su bianco, è in
[docs/security.it.md](docs/security.it.md).

## Come gira in produzione

Un piccolo VPS a Francoforte esegue Caddy, il frontend Next.js e il backend
FastAPI in container blindati; il database è un PostgreSQL gestito nella
stessa regione, quindi sul server non c'è nessun dato. La CI pubblica le
immagini su ghcr.io, il server le scarica ogni cinque minuti, esegue le
migrazioni e torna da solo alla versione precedente se quella nuova non
risponde. All'inizio girava su Vercel più un VPS;
[docs/deployment.it.md](docs/deployment.it.md) racconta perché è cambiato,
quanto costa e come preparare un server nuovo.

## Documentazione

- [Architettura](docs/architecture.it.md)
- [Sicurezza](docs/security.it.md)
- [Integrazioni](docs/integrations.it.md)
- [Deploy](docs/deployment.it.md)
- [Decisioni architetturali (ADR, in inglese)](docs/adr/README.md)

L'interfaccia è in italiano, come il vocabolario di dominio nel codice
(proforma, centro, operatore): l'applicazione è nata per utenti italiani e
nel codice si usano le loro parole. Tutto il resto è in inglese.
