from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from app import health
from app.attribution import projection_routes, sector_routes
from app.attribution import routes as attribution_routes
from app.auth import admin, devices, routes
from app.bank import routes as bank_routes
from app.config import get_settings
from app.contracts import routes as contract_routes
from app.costs import routes as cost_routes
from app.dunning import routes as dunning_routes
from app.fic import routes as fic_routes
from app.limits import BodySizeLimit
from app.notifications import routes as notification_routes
from app.proforma import routes as proforma_routes
from app.reminders import routes as reminder_routes
from app.signature import routes as signature_routes

# Methods that change nothing: no CSRF protection needed.
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Webhooks come from external servers, not from a browser: they have no Origin
# header. They are protected by the HMAC signature checked in their endpoint
# (ADR-0010).
WEBHOOK_PREFIX = "/api/webhooks/"


def create_app() -> FastAPI:
    # A function instead of an object created at import: uvicorn calls it with
    # --factory and tests can create an app with the configuration they want,
    # without a .env file.
    settings = get_settings()

    # In production the automatic API documentation (/docs, /openapi.json) is
    # off: it would list every endpoint and its parameters to anyone.
    docs_enabled = not settings.is_production
    app = FastAPI(
        title="EyesOn",
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
    )

    # Second defence against CSRF, after the SameSite=Strict cookie: every
    # request that changes data must declare that it comes from our frontend.
    # Browsers set the Origin header themselves and another site cannot fake
    # it. See ADR-0003.
    @app.middleware("http")
    async def check_origin(request: Request, call_next):
        if request.method not in SAFE_METHODS and not request.url.path.startswith(WEBHOOK_PREFIX):
            origin = request.headers.get("origin")
            if origin not in settings.allowed_origins:
                return JSONResponse(
                    {"detail": "Richiesta rifiutata: origine non consentita"},
                    status_code=status.HTTP_403_FORBIDDEN,
                )
        return await call_next(request)

    # By default, when a field is invalid FastAPI answers 422 echoing the
    # received value ("input"). For a password field that would mean sending
    # the password back in clear, where it can end up in logs and debugging
    # tools. We keep only where the error is and what is wrong.
    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError):
        details = [
            {"loc": detail["loc"], "msg": detail["msg"], "type": detail["type"]}
            for detail in error.errors()
        ]
        return JSONResponse({"detail": details}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    # No CORS middleware, on purpose: the browser only talks to Next.js, which
    # forwards the calls from the same domain. Without CORS the browser blocks
    # any other site that tries to call these APIs. TrustedHost goes last:
    # middleware added later runs earlier, and an invalid Host must be dropped
    # before anything else.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    # Added last = the first to see the request.
    app.add_middleware(BodySizeLimit)

    app.include_router(health.router, prefix="/api")
    app.include_router(routes.router, prefix="/api")
    app.include_router(devices.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")
    app.include_router(fic_routes.router, prefix="/api")
    app.include_router(contract_routes.router, prefix="/api")
    app.include_router(attribution_routes.router, prefix="/api")
    app.include_router(sector_routes.router, prefix="/api")
    app.include_router(projection_routes.router, prefix="/api")
    app.include_router(cost_routes.router, prefix="/api")
    app.include_router(proforma_routes.router, prefix="/api")
    app.include_router(bank_routes.router, prefix="/api")
    app.include_router(signature_routes.router, prefix="/api")
    app.include_router(notification_routes.router, prefix="/api")
    app.include_router(reminder_routes.router, prefix="/api")
    app.include_router(dunning_routes.router, prefix="/api")
    return app
