# Integrations

[Italiano](integrations.it.md)

EyesOn talks to four external services. Each one is optional: without its
keys in the `.env` the related page says it is not configured and the rest
of the app keeps working. Keys never go in the database or the browser.

| Service | Used for | Direction | Auth |
|---|---|---|---|
| Fatture in Cloud | importing invoices, issuing proformas | outbound | OAuth2, encrypted tokens |
| YouSign | e-signature of contracts | outbound + webhook | API key, HMAC webhooks |
| Resend | payment reminder emails | outbound | API key |
| Web Push | notifications on phones and desktops | outbound | VAPID key pair |

All outbound calls share one HTTP client with timeouts. Errors from a
provider become a short Italian message for the user and a 502, without
internal details.

## Fatture in Cloud (ADR-0006)

Fatture in Cloud (FIC) is where the company already issues and receives its
invoices. EyesOn reads from it and writes exactly one kind of document.

**Connecting.** The admin presses "Collega" on the Integrations page and goes
through the standard OAuth2 authorization code flow. The callback lands on
the frontend domain and is forwarded to the backend. Because the session
cookie is `SameSite=Strict`, it does not travel on a redirect coming from
another site, so the `state` parameter is what ties the callback to the
admin who started it: it is random, stored only as a hash, valid for 10
minutes and usable once. Access and refresh tokens are encrypted with Fernet
and refreshed automatically 5 minutes before they expire.

**Scopes.** The app asks for the minimum:

```
entity.clients:r  entity.suppliers:r
issued_documents.invoices:r  issued_documents.credit_notes:r
issued_documents.proformas:a  received_documents:r
```

Read-only everywhere, write access only on proformas.

**Proformas only.** `FicClient.create_proforma` checks the document type as
the very last step before the network and refuses anything that is not a
proforma. An invoice issued by mistake would be sent to the national
e-invoicing system (SdI) and could not be deleted, so this check exists both
in the scopes and in code, and it is covered by a test that never reaches
the network. Proformas are issued from a preview that shows exactly what
will be sent.

**Import.** A sync imports one year at a time: issued invoices and credit
notes, received documents, their lines and counterparts. It runs in the
background (a full year takes from seconds to a few minutes, longer than a
proxied HTTP request should wait), and the page polls its status every three
seconds.

- Documents are fetched in pages of 100 and processed per page: one query
  for the documents already present, one for unseen counterparts, one flush.
  A test counts the queries so that 250 invoices cost a handful of round
  trips, not 250.
- Credit notes are stored with negative amounts, so totals are right
  without special cases.
- The year is imported all or nothing: an error in the middle rolls back.
- HTTP 429 responses are retried after the `Retry-After` delay, at most three
  times.
- Only one sync runs at a time. A sync left "running" by a restart is closed
  when the container starts, and the update script postpones a deploy while
  an import is running.
- For expenses that name no center, EyesOn downloads the e-invoice XML and
  reads the useful text from it (contract codes often identify the
  property). The parser does not expand entities and attachment URLs are
  checked before download.

After each import the attribution engine runs again (ADR-0007) and the
dashboard reflects the new data.

## YouSign (ADR-0010)

Contracts are generated as PDFs from an editable template and sent for
e-signature through the YouSign v3 API.

1. "Invia alla firma" creates a signature request, uploads the PDF, adds the
   operator as signer with the email on the contract and activates it.
2. While it is out for signature the contract is locked: nothing in it can
   change.
3. YouSign calls `POST /api/webhooks/yousign` when something happens. The
   body is verified against the `X-Yousign-Signature-256` header (HMAC-SHA256
   with the webhook secret, constant-time comparison) before anything else;
   without a configured secret every webhook is rejected. Bodies over a small
   size limit are rejected too.
4. `signature_request.done` downloads the signed PDF and marks the contract
   signed; `declined`, `expired` and `canceled` put it back to draft.
   Intermediate and unknown events are ignored, and a repeated event changes
   nothing (YouSign retries deliveries).

`YOUSIGN_SANDBOX=true` uses the sandbox environment, where no document has
legal value and only signers belonging to the YouSign account can be
activated. The app explains that case in Italian and does not leave
half-created requests behind.

## Resend (ADR-0011)

Overdue invoices and proformas can be chased by email. The user picks a
template, EyesOn fills in recipient, subject and body (placeholders such as
`{documento}`, `{scadenza}`, `{residuo}`), the user can edit everything and
sends. The email address is remembered for that operator.

- A single API call: `POST https://api.resend.com/emails`. The sender must
  belong to the domain verified on Resend; replies go to
  `DUNNING_REPLY_TO`.
- Header injection is not possible: newlines in the subject are rejected and
  the recipient must be one plain address.
- User text placed into the HTML body is escaped.
- Every email sent is stored in the history and in the audit log; a refused
  send leaves no trace in the history.

**Automatic dunning** can be switched on from the page: every morning at 8
the server sends the first reminder after N days late and the second M days
after the first, then stops (anything further is manual). It only writes to
operators with a known email, and it pauses on its own when the latest bank
statement is too old, because it could otherwise chase someone who already
paid.

## Web Push (ADR-0012)

EyesOn is an installable PWA and sends standard Web Push notifications, with
no third-party push service.

- The backend encrypts each message with the browser's keys (RFC 8291,
  `http-ece`) and signs the request with the VAPID key (RFC 8292,
  `py-vapid`). Works on Chrome, Edge, Firefox, Safari, and on iPhone from
  iOS 16.4 when the app is installed on the Home screen.
- Each user enables notifications per device, and chooses per type what to
  receive. Daily alerts go out at 8 (spots expiring, documents still to
  attribute, overdue proformas, today's reminders); event alerts go out
  right away (contract signed, proforma paid, FIC import finished, **a new
  login on your account**).
- Subscription endpoints are accepted only on the known push services, over
  https, without custom ports, credentials or redirects (SSRF protection,
  see [security](security.md#ssrf)). At most 10 devices per user.
- Logging out unsubscribes the device, so on a shared PC the next person
  does not get the previous user's notifications.
- The service worker shows notifications and opens app pages only; it caches
  nothing, because the data is confidential and must always be fresh.

## Bank statements

Not a live integration but worth a note: statements are uploaded as CSV
exports from the bank. The parser recognises encoding (UTF-8 or
Windows-1252), separator, header rows and column layout (single signed
amount or debit/credit columns), Italian and ISO dates. Uploading the same
file twice creates no duplicates. Matching rules are described in ADR-0009.
