# 0010. E-signature with YouSign and signed webhooks

Status: accepted

## Context

Contracts are signed remotely by operators. A European provider with an API
and a sandbox was needed.

## Decision

YouSign v3. The app creates the signature request, uploads the generated
PDF, adds the signer and activates it. While out for signature the contract
is locked. Outcomes arrive by webhook, verified with HMAC-SHA256 against the
webhook secret in constant time; without a configured secret every webhook
is refused. Terminal events update the contract and store the signed PDF;
intermediate, unknown and repeated events change nothing. The API key and
the secret stay in the backend `.env`.

## Consequences

The webhook endpoint is public by necessity and is exempt from the Origin
check, so its own verification is what protects it. Tests cover wrong
signatures, missing secrets, oversized bodies and replays.
