"""Shape of the data going in and out of the authentication API.

The equivalent of Laravel's FormRequest (in) and API Resource (out): FastAPI
validates requests with these classes and answers 422 on its own when a field
is missing or wrong.
"""

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.auth.models import Role


def _normalize_email(value: str) -> str:
    value = value.strip().lower()
    # Deliberately simple check: the email is a username, not a mailbox to
    # write to. And it is typed by the admin, not by a stranger.
    local, _, domain = value.partition("@")
    if not local or "." not in domain:
        raise ValueError("Email non valida")
    return value


Email = Annotated[str, Field(min_length=3, max_length=254), AfterValidator(_normalize_email)]

# At least 12 characters and no forced uppercase or symbols: the rule
# recommended by OWASP ASVS and NIST. A long phrase is safer and easier to
# remember than "P@ssw0rd!". The maximum stops anyone from sending huge
# passwords just to keep the server busy hashing.
NewPassword = Annotated[str, Field(min_length=12, max_length=128)]
# No minimum on login: a wrong password must always give the same error,
# whatever its length.
AnyPassword = Annotated[str, Field(max_length=128)]
TotpCode = Annotated[str, Field(min_length=6, max_length=6, pattern=r"^\d{6}$")]


class LoginRequest(BaseModel):
    email: Email
    password: AnyPassword
    # "Remember this device for 30 days". It only counts here when two-factor
    # authentication is off; with it on, the value sent with the code wins.
    remember: bool = False


class LoginResponse(BaseModel):
    # What the frontend has to show after the right password. "done": already
    # logged in, because two-factor authentication is off.
    next_step: Literal["setup_2fa", "verify_2fa", "done"]


class TotpSetupResponse(BaseModel):
    qr_code: str
    # The same key as the QR, to type by hand if the phone cannot scan it.
    secret: str


class TotpCodeRequest(BaseModel):
    code: TotpCode
    # "Remember this device for 30 days".
    remember: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: AnyPassword
    new_password: NewPassword


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    role: Role
    must_change_password: bool
    totp_enabled: bool
    is_active: bool


class UserCreate(BaseModel):
    email: Email
    name: Annotated[str, Field(min_length=1, max_length=100)]
    role: Role
    temporary_password: NewPassword


class UserUpdate(BaseModel):
    # All optional: send only what changes.
    name: Annotated[str, Field(min_length=1, max_length=100)] | None = None
    role: Role | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    temporary_password: NewPassword


class Reauthentication(BaseModel):
    # The password of whoever performs an operation that cannot be undone.
    password: AnyPassword


class AuditEntryOut(BaseModel):
    id: int
    created_at: datetime
    action: str
    user_email: str | None
    ip: str | None
    details: dict[str, Any]
