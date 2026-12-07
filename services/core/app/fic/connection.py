"""Connect, refresh and disconnect the Fatture in Cloud account (ADR-0006).

The connection uses OAuth2, the same mechanism as "Sign in with Google":
1. the admin clicks "Connect": we hand out the URL of the FIC page;
2. on FIC they accept the permissions; FIC sends the browser back to our
   /callback with a one-time code;
3. the backend exchanges the code for the tokens, encrypts and stores them.
"""

import secrets
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import security
from app.auth.models import User
from app.config import get_settings
from app.fic.client import FicClient, FicError, TokenSet, authorization_url
from app.fic.models import FicConnection, OAuthState

STATE_LIFETIME = timedelta(minutes=10)
# We refresh the access token 5 minutes before it expires, not after: a long
# sync must not stop halfway.
REFRESH_MARGIN = timedelta(minutes=5)


def get_connection(db: Session) -> FicConnection | None:
    return db.scalar(select(FicConnection))


def start(db: Session, user: User) -> str:
    """Prepare the connection and return the FIC authorisation URL."""
    settings = get_settings()
    if not settings.fic_configured:
        raise FicError(
            "Fatture in Cloud non è configurato: mancano FIC_CLIENT_ID e FIC_CLIENT_SECRET"
        )

    state = secrets.token_urlsafe(32)
    # Clean up expired states, so the table does not grow forever.
    db.execute(delete(OAuthState).where(OAuthState.expires_at < security.utc_now()))
    db.add(
        OAuthState(
            id=security.hash_session_token(state),
            user_id=user.id,
            expires_at=security.utc_now() + STATE_LIFETIME,
        )
    )
    db.commit()
    return authorization_url(settings.fic_client_id or "", settings.fic_redirect_uri, state)


def complete(db: Session, client: FicClient, code: str, state: str) -> FicConnection:
    """Back from FIC: check the state, get the tokens and store them encrypted."""
    saved = db.get(OAuthState, security.hash_session_token(state))
    if saved is None or saved.expires_at < security.utc_now():
        raise FicError("Richiesta di collegamento non valida o scaduta, riprova")
    user_id = saved.user_id
    # A state is valid once: we delete it right away.
    db.delete(saved)
    db.commit()

    settings = get_settings()
    tokens = client.exchange_code(
        code,
        settings.fic_client_id or "",
        _client_secret(),
        settings.fic_redirect_uri,
    )
    companies = client.companies(tokens.access_token)

    connection = get_connection(db) or FicConnection()
    _store_tokens(connection, tokens)
    connection.companies = companies
    # With a single company we pick it; with several, the admin picks one on
    # the Integrations page.
    first = companies[0] if len(companies) == 1 else None
    connection.company_id = first["id"] if first else None
    connection.company_name = first["name"] if first else None
    connection.connected_by = user_id
    db.add(connection)
    db.commit()
    return connection


def select_company(db: Session, company_id: int) -> FicConnection:
    connection = _require_connection(db)
    company = next((c for c in connection.companies if c["id"] == company_id), None)
    if company is None:
        raise FicError("Azienda non trovata tra quelle dell'account collegato")
    connection.company_id = company["id"]
    connection.company_name = company["name"]
    db.commit()
    return connection


def access_token(db: Session, client: FicClient) -> tuple[str, int]:
    """A valid access token and the company to work on. Refresh it if needed."""
    connection = _require_connection(db)
    if connection.company_id is None:
        raise FicError("Scegli l'azienda di Fatture in Cloud nella pagina Integrazioni")

    if connection.expires_at - REFRESH_MARGIN <= security.utc_now():
        tokens = client.refresh(
            security.decrypt(connection.refresh_token_encrypted),
            get_settings().fic_client_id or "",
            _client_secret(),
        )
        _store_tokens(connection, tokens)
        db.commit()
    return security.decrypt(connection.access_token_encrypted), connection.company_id


def disconnect(db: Session) -> None:
    db.execute(delete(FicConnection))
    db.commit()


def _store_tokens(connection: FicConnection, tokens: TokenSet) -> None:
    connection.access_token_encrypted = security.encrypt(tokens.access_token)
    connection.refresh_token_encrypted = security.encrypt(tokens.refresh_token)
    connection.expires_at = security.utc_now() + timedelta(seconds=tokens.expires_in)


def _require_connection(db: Session) -> FicConnection:
    connection = get_connection(db)
    if connection is None:
        raise FicError("Fatture in Cloud non è collegato")
    return connection


def _client_secret() -> str:
    secret = get_settings().fic_client_secret
    return secret.get_secret_value() if secret else ""
