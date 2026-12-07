# Integrazioni

[English](integrations.md)

EyesOn parla con quattro servizi esterni. Ognuno è facoltativo: senza le sue
chiavi nel `.env` la pagina relativa dice che non è configurato e il resto
dell'applicazione continua a funzionare. Le chiavi non vanno mai nel
database né nel browser.

| Servizio | A cosa serve | Direzione | Autenticazione |
|---|---|---|---|
| Fatture in Cloud | importare fatture, emettere proforma | in uscita | OAuth2, token cifrati |
| YouSign | firma elettronica dei contratti | in uscita + webhook | chiave API, webhook HMAC |
| Resend | email di sollecito | in uscita | chiave API |
| Web Push | notifiche su telefoni e computer | in uscita | coppia di chiavi VAPID |

Tutte le chiamate in uscita usano lo stesso client HTTP con i timeout. Gli
errori di un fornitore diventano un breve messaggio in italiano per
l'utente e un 502, senza dettagli interni.

## Fatture in Cloud (ADR-0006)

Fatture in Cloud (FIC) è dove l'azienda emette e riceve già le sue fatture.
EyesOn legge da lì e scrive un solo tipo di documento.

**Collegamento.** L'admin preme "Collega" nella pagina Integrazioni e segue
il flusso standard OAuth2 con codice di autorizzazione. Il ritorno arriva
sul dominio del frontend e viene girato al backend. Siccome il cookie di
sessione è `SameSite=Strict`, non viaggia in un redirect che arriva da un
altro sito: a legare il ritorno all'admin che ha avviato il collegamento è
il parametro `state`, casuale, salvato solo come hash, valido 10 minuti e
utilizzabile una volta. I token di accesso e di rinnovo sono cifrati con
Fernet e si rinnovano da soli 5 minuti prima della scadenza.

**Permessi.** L'applicazione chiede il minimo:

```
entity.clients:r  entity.suppliers:r
issued_documents.invoices:r  issued_documents.credit_notes:r
issued_documents.proformas:a  received_documents:r
```

Sola lettura ovunque, scrittura solo sui proforma.

**Solo proforma.** `FicClient.create_proforma` controlla il tipo di
documento come ultimissimo passo prima della rete e rifiuta tutto ciò che
non è un proforma. Una fattura emessa per errore andrebbe al Sistema di
Interscambio e non si potrebbe cancellare, quindi il controllo c'è sia nei
permessi sia nel codice, ed è coperto da un test che non arriva mai alla
rete. I proforma si emettono da un'anteprima che mostra esattamente cosa
verrà inviato.

**Import.** Una sincronizzazione importa un anno alla volta: fatture e note
di credito emesse, documenti ricevuti, le loro righe e le controparti. Gira
in background (un anno intero richiede da qualche secondo a pochi minuti,
più di quanto dovrebbe aspettare una richiesta HTTP che passa da un proxy),
e la pagina ne controlla lo stato ogni tre secondi.

- I documenti arrivano in pagine da 100 e si elaborano pagina per pagina:
  una query per i documenti già presenti, una per le controparti mai viste,
  un salvataggio. Un test conta le query, così 250 fatture costano poche
  domande al database, non 250.
- Le note di credito sono salvate con importi negativi, così i totali
  tornano senza casi particolari.
- L'anno si importa tutto o niente: un errore a metà annulla il giro.
- Le risposte HTTP 429 si riprovano dopo l'attesa indicata in `Retry-After`,
  al massimo tre volte.
- Gira una sola sincronizzazione alla volta. Una rimasta "in corso" per un
  riavvio viene chiusa all'avvio del container, e lo script di
  aggiornamento rimanda il deploy mentre un import sta lavorando.
- Per le spese che non nominano un centro, EyesOn scarica l'XML della
  fattura elettronica e ne legge il testo utile (spesso il codice del
  contratto identifica l'immobile). Il parser non espande le entità e gli
  indirizzi degli allegati vengono controllati prima di scaricarli.

Dopo ogni import il motore di attribuzione riparte (ADR-0007) e la
dashboard mostra i dati nuovi.

## YouSign (ADR-0010)

I contratti diventano PDF a partire da un modello modificabile e si mandano
in firma elettronica con l'API v3 di YouSign.

1. "Invia alla firma" crea la richiesta di firma, carica il PDF, aggiunge
   l'operatore come firmatario con l'email del contratto e la attiva.
2. Finché è in firma il contratto è bloccato: non si può cambiare niente.
3. YouSign chiama `POST /api/webhooks/yousign` quando succede qualcosa. Il
   corpo viene verificato con l'header `X-Yousign-Signature-256`
   (HMAC-SHA256 con il segreto del webhook, confronto a tempo costante)
   prima di tutto il resto; senza un segreto configurato ogni webhook viene
   rifiutato. Anche i corpi oltre un piccolo limite di dimensione vengono
   rifiutati.
4. `signature_request.done` scarica il PDF firmato e segna il contratto come
   firmato; `declined`, `expired` e `canceled` lo riportano in bozza. Gli
   eventi intermedi e quelli sconosciuti si ignorano, e un evento ripetuto
   non cambia nulla (YouSign ritenta le consegne).

`YOUSIGN_SANDBOX=true` usa l'ambiente di prova, dove nessun documento ha
valore legale e si possono attivare solo firmatari dell'account YouSign.
L'applicazione spiega il caso in italiano e non lascia richieste a metà.

## Resend (ADR-0011)

Fatture e proforma scaduti si possono sollecitare via email. L'utente
sceglie un modello, EyesOn compila destinatario, oggetto e testo (con
segnaposto come `{documento}`, `{scadenza}`, `{residuo}`), l'utente può
cambiare tutto e invia. L'indirizzo email resta ricordato per
quell'operatore.

- Una sola chiamata API: `POST https://api.resend.com/emails`. Il mittente
  deve appartenere al dominio verificato su Resend; le risposte vanno a
  `DUNNING_REPLY_TO`.
- Non si possono iniettare header: gli a capo nell'oggetto vengono
  rifiutati e il destinatario deve essere un solo indirizzo semplice.
- Il testo dell'utente inserito nell'HTML viene sottoposto a escape.
- Ogni email inviata finisce nello storico e nel registro delle azioni; un
  invio rifiutato non lascia traccia nello storico.

**I solleciti automatici** si accendono dalla pagina: ogni mattina alle 8 il
server manda il primo sollecito dopo N giorni di ritardo e il secondo M
giorni dopo il primo, poi si ferma (oltre si va a mano). Scrive solo agli
operatori con un'email nota, e si mette in pausa da solo quando l'ultimo
estratto conto è troppo vecchio, perché altrimenti potrebbe sollecitare chi
ha già pagato.

## Web Push (ADR-0012)

EyesOn è una PWA installabile e manda notifiche Web Push standard, senza
servizi push di terze parti.

- Il backend cifra ogni messaggio con le chiavi del browser (RFC 8291,
  `http-ece`) e firma la richiesta con la chiave VAPID (RFC 8292,
  `py-vapid`). Funziona su Chrome, Edge, Firefox, Safari e su iPhone da iOS
  16.4 con l'applicazione installata nella schermata Home.
- Ogni utente attiva le notifiche per dispositivo e sceglie per tipo cosa
  ricevere. Gli avvisi giornalieri partono alle 8 (spot in scadenza,
  documenti ancora da attribuire, proforma scaduti, promemoria del giorno);
  quelli legati a un evento partono subito (contratto firmato, proforma
  pagato, import da FIC finito, **un nuovo accesso al tuo account**).
- Gli indirizzi delle iscrizioni si accettano solo sui servizi push noti, in
  https, senza porte diverse, credenziali o redirect (protezione SSRF, vedi
  [sicurezza](security.it.md#ssrf)). Al massimo 10 dispositivi per utente.
- Uscendo il dispositivo si disiscrive, così su un PC condiviso chi entra
  dopo non riceve le notifiche dell'utente precedente.
- Il service worker mostra le notifiche e apre solo pagine
  dell'applicazione; non mette in cache niente, perché i dati sono riservati
  e devono arrivare sempre aggiornati.

## Estratti conto

Non è un'integrazione in tempo reale ma vale una nota: gli estratti conto si
caricano come export CSV della banca. Il parser riconosce da solo codifica
(UTF-8 o Windows-1252), separatore, righe di intestazione e disposizione
delle colonne (un solo importo con segno oppure colonne dare/avere), date
italiane e ISO. Caricare due volte lo stesso file non crea doppioni. Le
regole di abbinamento sono descritte nell'ADR-0009.
