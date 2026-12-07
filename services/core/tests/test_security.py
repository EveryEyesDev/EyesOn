import time

import pyotp

from app.auth import security


def test_password_verified_only_when_right():
    password_hash = security.hash_password("una frase abbastanza lunga")
    assert security.verify_password(password_hash, "una frase abbastanza lunga")
    assert not security.verify_password(password_hash, "una frase sbagliata")
    # A damaged hash must not blow up the login, only make it fail.
    assert not security.verify_password("non-un-hash", "qualsiasi")


def test_password_does_not_appear_in_the_hash():
    assert "segreta-lunghissima" not in security.hash_password("segreta-lunghissima")


def test_session_token_stored_only_as_a_hash():
    token, token_hash = security.new_session_token()
    assert token != token_hash
    assert security.hash_session_token(token) == token_hash


def test_encryption_reversible_only_with_the_key():
    encrypted = security.encrypt("JBSWY3DPEHPK3PXP")
    assert "JBSWY3DPEHPK3PXP" not in encrypted
    assert security.decrypt(encrypted) == "JBSWY3DPEHPK3PXP"


def test_2fa_code_valid_only_once():
    secret = security.new_totp_secret()
    code = pyotp.TOTP(secret).now()
    step = security.verify_totp(secret, code, last_used_step=None)
    assert step is not None
    # The same code, reused, is no longer valid.
    assert security.verify_totp(secret, code, last_used_step=step) is None


def test_2fa_code_of_the_previous_period_is_accepted():
    # The phone may be a few seconds behind.
    secret = security.new_totp_secret()
    previous_code = pyotp.TOTP(secret).at(time.time() - 30)
    assert security.verify_totp(secret, previous_code, last_used_step=None) is not None


def test_old_or_malformed_2fa_code_is_rejected():
    secret = security.new_totp_secret()
    old_code = pyotp.TOTP(secret).at(time.time() - 120)
    assert security.verify_totp(secret, old_code, last_used_step=None) is None
    assert security.verify_totp(secret, "12a456", last_used_step=None) is None
    assert security.verify_totp(secret, "12345", last_used_step=None) is None


def test_qr_code_is_an_svg_image():
    qr = security.totp_qr_code(security.new_totp_secret(), "mario@esempio.it")
    assert qr.startswith("data:image/svg+xml")
