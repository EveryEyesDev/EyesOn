"""The cryptographic tools of authentication, all in one place.

No login logic here: only passwords, tokens, encryption and 2FA codes.
"""

import hashlib
import hmac
import secrets
import time
from datetime import UTC, datetime

import pyotp
import segno
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet

from app.config import get_settings

# argon2id with the parameters recommended by the library (RFC 9106). Slow on
# purpose: trying millions of stolen passwords becomes impractical.
_hasher = PasswordHasher()

# Hash of a password nobody uses. When someone tries to log in with an email
# that does not exist, we still verify the password against this hash: the
# response takes the same time and does not reveal which emails are registered.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

TOTP_ISSUER = "EyesOn"
TOTP_PERIOD = 30


def utc_now() -> datetime:
    return datetime.now(UTC)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def waste_password_check(password: str) -> None:
    verify_password(_DUMMY_HASH, password)


def password_needs_rehash(password_hash: str) -> bool:
    # True if the hash was made with weaker parameters than the current ones:
    # on a successful login we redo it, so hashes upgrade themselves.
    return _hasher.check_needs_rehash(password_hash)


def new_session_token() -> tuple[str, str]:
    """Return (token for the cookie, hash to store in the database)."""
    token = secrets.token_urlsafe(32)
    return token, hash_session_token(token)


def hash_session_token(token: str) -> str:
    # SHA-256 is enough: the token is already random and long, no need for a
    # slow hash like for passwords.
    return hashlib.sha256(token.encode()).hexdigest()


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def _fernet() -> Fernet:
    # Fernet = AES-128 in CBC mode plus HMAC-SHA256: it encrypts and guarantees
    # the ciphertext was not tampered with.
    return Fernet(get_settings().encryption_key.get_secret_value())


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_qr_code(secret: str, email: str) -> str:
    """The QR to scan with the authenticator app, as a data: URI image."""
    uri = pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=TOTP_ISSUER)
    return segno.make_qr(uri, error="m").svg_data_uri(scale=5)


def verify_totp(secret: str, code: str, last_used_step: int | None) -> int | None:
    """Check a 6-digit code. Return the time step used, or None.

    The codes of the previous and next 30 seconds are accepted too, because the
    phone clock can be slightly ahead or behind. A step that was already used
    is not accepted again: whoever sees a code on someone else's screen cannot
    reuse it.
    """
    if len(code) != 6 or not code.isdigit():
        return None
    totp = pyotp.TOTP(secret)
    current_step = int(time.time()) // TOTP_PERIOD
    for step in (current_step - 1, current_step, current_step + 1):
        if last_used_step is not None and step <= last_used_step:
            continue
        # compare_digest compares in constant time: it does not reveal how many
        # digits are right by measuring how long the response takes.
        if hmac.compare_digest(totp.generate_otp(step), code):
            return step
    return None
