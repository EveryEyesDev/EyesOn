"""Sending a push notification following the Web Push standard (ADR-0012).

Three steps for every notification:
1. encrypt the message with the browser keys (RFC 8291, "aes128gcm"): the push
   service that carries it (Google, Mozilla, Apple, Microsoft) cannot read it;
2. sign the request with our VAPID key (RFC 8292): the push service accepts
   messages for that browser only from whoever holds the key the browser
   subscribed with;
3. send it with a POST to the push service URL.
"""

import base64
import os
import time
from urllib.parse import urlsplit

import http_ece
import httpx2
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid

# Browser push services. The URL the backend POSTs to comes from the browser:
# without this list a user could register an internal address (e.g.
# http://169.254.169.254/ on AWS) and make the server send requests where it
# should not (SSRF, OWASP). Only https and only these hosts.
PUSH_HOSTS = {
    "fcm.googleapis.com",  # Chrome, Edge on Android, Samsung Internet
    "updates.push.services.mozilla.com",  # Firefox
    "web.push.apple.com",  # Safari and installed apps on iPhone
}
PUSH_HOST_SUFFIXES = (".notify.windows.com",)  # Edge on Windows

TIMEOUT_SECONDS = 15
# How long the push service may wait if the phone is off: one day.
TTL_SECONDS = 24 * 60 * 60


def is_allowed_endpoint(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    host = parts.hostname or ""
    return (
        parts.scheme == "https"
        and parts.port in (None, 443)
        # No "user:password@host": it could fool whoever reads the URL.
        and parts.username is None
        and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES))
    )


def b64url_decode(value: str) -> bytes:
    # Browsers send the keys as URL-safe base64 without the trailing "=": we
    # add them back before decoding.
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def public_key(private_key: str) -> str:
    """The VAPID public key, handed to the browser when it subscribes."""
    raw = Vapid.from_string(private_key=private_key).public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def new_private_key() -> str:
    """A new VAPID private key, in the format that goes into the .env."""
    key = ec.generate_private_key(ec.SECP256R1())
    raw = key.private_numbers().private_value.to_bytes(32, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def encrypt(payload: bytes, p256dh: str, auth: str) -> bytes:
    # A throwaway key for every message, plus a random salt: two identical
    # messages never produce the same ciphertext.
    return http_ece.encrypt(
        payload,
        salt=os.urandom(16),
        private_key=ec.generate_private_key(ec.SECP256R1()),
        dh=b64url_decode(p256dh),
        auth_secret=b64url_decode(auth),
        version="aes128gcm",
    )


def send(
    http: httpx2.Client,
    endpoint: str,
    p256dh: str,
    auth: str,
    payload: bytes,
    private_key: str,
    subject: str,
) -> int:
    """Send a notification. Return the HTTP status of the push service."""
    if not is_allowed_endpoint(endpoint):
        # Already checked at subscription time: this is the second barrier.
        raise ValueError("Indirizzo del servizio push non consentito")
    parts = urlsplit(endpoint)
    claims = {
        "sub": subject,
        # The push service checks that the signature is meant for it.
        "aud": f"{parts.scheme}://{parts.netloc}",
        "exp": int(time.time()) + 12 * 60 * 60,
    }
    headers = Vapid.from_string(private_key=private_key).sign(claims)
    headers.update(
        {
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(TTL_SECONDS),
            "Urgency": "normal",
        }
    )
    response = http.post(
        endpoint,
        content=encrypt(payload, p256dh, auth),
        headers=headers,
        timeout=TIMEOUT_SECONDS,
        # A push service does not redirect: a redirect is ignored, not
        # followed.
        follow_redirects=False,
    )
    return response.status_code
