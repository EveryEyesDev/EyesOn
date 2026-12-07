"""Command line tasks, in the spirit of Laravel's artisan.

Usage (from services/core):
    uv run python -m app.cli create-admin --email mario@example.com --name "Mario Rossi"
    uv run python -m app.cli generate-push-key
    uv run python -m app.cli send-notifications
    uv run python -m app.cli send-dunning
    uv run python -m app.cli import-centers centers.csv
    uv run python -m app.cli import-sectors sectors.csv
    uv run python -m app.cli import-operators operators.csv
    uv run python -m app.cli export-rules rules.csv
    uv run python -m app.cli import-rules rules.csv
    uv run python -m app.cli export-config config.json
    uv run python -m app.cli import-config config.json
    uv run python -m app.cli close-interrupted-imports
    uv run python -m app.cli import-running
    uv run python -m app.cli demo-load
    uv run python -m app.cli demo-statement demo-statement.csv
    uv run python -m app.cli demo-remove
    uv run python -m app.cli check-attribution

create-admin bootstraps the first admin: without one nobody can create users
from the app. The password is typed in the terminal and never echoed.
generate-push-key prints a fresh VAPID key for the .env (ADR-0012).
send-notifications sends the daily notifications and the automatic dunning
emails; on the server a systemd timer runs it every morning.
import-centers, import-sectors and import-operators load the initial
configuration from CSV files (ADR-0007); after that everything is edited from
the app. export-rules/import-rules move the manual attribution choices between
databases, and export-config/import-config do the same for the whole
configuration in a single JSON file.
close-interrupted-imports runs when the container starts, import-running is
used by deploy/update.sh to avoid restarting the backend in the middle of an
import (exit code 0 means an import is running).
demo-load, demo-statement and demo-remove add and remove the demo data
(ADR-0013). check-attribution prints totals and a digest of the attribution
for every year, to compare two environments.
"""

import argparse
import getpass
import sys
from datetime import date
from pathlib import Path

import httpx2
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, demo
from app.attribution import configuration, fingerprint, imports, rules_io
from app.auth import security
from app.auth.models import Role, User
from app.auth.schemas import UserCreate
from app.config import get_settings
from app.database import get_engine
from app.dunning import service as dunning
from app.dunning.resend import ResendClient
from app.fic import sync
from app.notifications import push, service

INVALID_FIELD_MESSAGES = {
    "email": "Invalid email address.",
    "name": "The name must be 1 to 100 characters long.",
    "temporary_password": "The password must be 12 to 128 characters long.",
}


def create_admin(email: str, name: str) -> None:
    password = getpass.getpass("Password (at least 12 characters): ")
    if password != getpass.getpass("Repeat the password: "):
        sys.exit("The two passwords do not match.")

    # Same rules as the API: lowercase email, password of at least 12 characters.
    try:
        data = UserCreate(email=email, name=name, role=Role.ADMIN, temporary_password=password)
    except ValidationError as error:
        # Never print the Pydantic error as is: it contains the input value,
        # so the password would end up on the terminal.
        fields = {str(detail["loc"][0]) for detail in error.errors()}
        sys.exit("\n".join(INVALID_FIELD_MESSAGES[field] for field in sorted(fields)))

    with Session(get_engine()) as db:
        if db.scalar(select(User).where(User.email == data.email)) is not None:
            sys.exit(f"A user with email {data.email} already exists.")
        user = User(
            email=data.email,
            name=data.name,
            role=Role.ADMIN,
            password_hash=security.hash_password(password),
            # They picked the password themselves: no need to change it.
            must_change_password=False,
        )
        db.add(user)
        db.flush()
        audit.record(db, "user_created", user=user, target=user.email, via="create-admin")
        db.commit()
    print(f"Admin {data.email} created. Two-factor authentication is set up at first login.")


def generate_push_key() -> None:
    # Like "php artisan key:generate --show": the key is copied into the .env.
    print("Add these lines to services/core/.env and restart the backend:")
    print(f"VAPID_PRIVATE_KEY={push.new_private_key()}")
    print("VAPID_SUBJECT=mailto:<email of whoever runs the app>")


def send_automatic_dunning() -> None:
    """Today's automatic dunning emails (ADR-0011), if enabled from the app."""
    settings = get_settings()
    if not settings.dunning_configured:
        print(
            "Automatic dunning: email sending is not configured (RESEND_API_KEY, DUNNING_SENDER)."
        )
        return
    key = settings.resend_api_key
    client = ResendClient(key.get_secret_value() if key else "")
    try:
        with Session(get_engine()) as db:
            report = dunning.send_automatic(
                db,
                client,
                date.today(),
                sender=settings.dunning_sender,
                reply_to=settings.dunning_reply_to or None,
            )
    finally:
        client.close()
    if report.paused:
        print(f"Automatic dunning paused: {report.paused}.")
    else:
        print(
            f"Automatic dunning: {report.sent} sent, {report.failed} failed, "
            f"{report.without_email} without an email address."
        )


def send_notifications() -> None:
    # The morning timer (eyeson-notifications) only runs this command, so the
    # automatic dunning emails go out from here too and the server does not
    # need a second timer.
    send_automatic_dunning()
    if not get_settings().push_configured:
        print("Notifications are not configured: VAPID_PRIVATE_KEY and VAPID_SUBJECT are missing.")
        return
    with Session(get_engine()) as db, httpx2.Client() as http:
        report = service.send_daily(db, http, date.today())
    print(f"{report.sent} sent, {report.failed} failed, {report.removed} expired subscriptions.")


def import_file(kind: str, path: Path) -> None:
    columns, load = {
        "centers": (imports.CENTER_COLUMNS, imports.import_centers),
        "sectors": (imports.SECTOR_COLUMNS, imports.import_sectors),
        "operators": (imports.OPERATOR_COLUMNS, imports.import_operator_sectors),
        "rules": (set(rules_io.COLUMNS), rules_io.import_rules),
    }[kind]
    try:
        rows = imports.read_rows(path, columns)
    except (OSError, imports.InvalidFile) as error:
        sys.exit(f"File not loaded: {error}")
    with Session(get_engine()) as db:
        report = load(db, rows)
        audit.record(db, f"{kind}_imported", file=path.name, created=report.created)
        db.commit()
    for warning in report.warnings:
        print(f"Warning: {warning}")
    print(f"{kind.capitalize()}: {report.created} created, {report.updated} updated.")


def export_configuration(path: Path) -> None:
    with Session(get_engine()) as db:
        data = configuration.save(db, path)
    print(
        f"Saved to {path}: {len(data.centri)} centers, {len(data.merceologie)} sectors, "
        f"{len(data.operatori)} operators, {len(data.regole)} rules."
    )
    print("The file contains customer and supplier names: keep it out of git.")


def import_configuration(path: Path) -> None:
    try:
        data = configuration.read(path)
    except (OSError, configuration.InvalidConfiguration) as error:
        sys.exit(f"File not loaded: {error}")
    with Session(get_engine()) as db:
        report = configuration.import_configuration(db, data)
        audit.record(
            db,
            "configuration_imported",
            file=path.name,
            **{name: section.created for name, section in report.sections.items()},
        )
        db.commit()
    for name, section in report.sections.items():
        for warning in section.warnings:
            print(f"Warning ({name}): {warning}")
        print(f"{name.capitalize()}: {section.created} created, {section.updated} updated.")
    print("Attribution recomputed for every imported year.")


def close_interrupted_imports() -> None:
    with Session(get_engine()) as db:
        closed = sync.close_interrupted_runs(db)
    if closed:
        print(f"FIC imports interrupted by the restart, now closed: {closed}.")


def import_running() -> None:
    # The exit code is the answer, like `test` in a shell: 0 means yes.
    with Session(get_engine()) as db:
        running = sync.is_running(db)
    print("A FIC import is running." if running else "No FIC import is running.")
    sys.exit(0 if running else 1)


def load_demo() -> None:
    with Session(get_engine()) as db:
        try:
            proformas = demo.load(db)
        except demo.DemoError as error:
            sys.exit(str(error))
        audit.record(db, "demo_loaded", proformas=len(proformas))
        db.commit()
    print(f"Demo loaded: {len(demo.CONTRACTS)} contracts, {len(proformas)} proformas, 2 templates.")
    print("On an empty database it also adds invented centers, customers and invoices.")
    print("Nothing was sent to Fatture in Cloud.")
    print("For the bank statement: python -m app.cli demo-statement demo-statement.csv")


def write_demo_statement(path: Path) -> None:
    data = demo.statement_csv()
    if str(path) == "-":
        sys.stdout.buffer.write(data)
    else:
        path.write_bytes(data)
        print(f"Demo bank statement saved to {path}: upload it from the Estratto conto page.")


def remove_demo() -> None:
    with Session(get_engine()) as db:
        removed = demo.remove(db)
        audit.record(
            db,
            "demo_removed",
            movements=removed.movements,
            proformas=removed.proformas,
            contracts=removed.contracts,
        )
        db.commit()
    print(
        f"Demo removed: {removed.contracts} contracts, {removed.proformas} proformas, "
        f"{removed.templates} templates, {removed.movements} demo bank movements"
        + (f", {removed.unlinked} movements unlinked" if removed.unlinked else "")
        + (
            f", {removed.documents} invoices, {removed.centers} centers"
            if removed.documents
            else ""
        )
        + "."
    )


def print_fingerprint() -> None:
    with Session(get_engine()) as db:
        years = fingerprint.fingerprint(db)
    for y in years:
        print(
            f"{y.year}: {y.documents} documents, {y.lines} lines | assigned: revenue "
            f"{y.revenue:,.2f}, cost {y.cost:,.2f} | unassigned: revenue "
            f"{y.unassigned_revenue:,.2f}, cost {y.unassigned_cost:,.2f} | digest {y.digest}"
        )
    print("Same documents and same configuration give the same digest.")


def main() -> None:
    # The Windows console cannot print every character (FIC names can contain
    # anything): a question mark is better than a crash.
    sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="Create a user with the admin role")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    commands.add_parser("generate-push-key", help="Print a new VAPID key")
    commands.add_parser("send-notifications", help="Send today's notifications")
    commands.add_parser("send-dunning", help="Send today's automatic dunning emails (if enabled)")
    for kind in ("centers", "sectors", "operators", "rules"):
        command = commands.add_parser(f"import-{kind}", help=f"Load {kind} from a CSV file")
        command.add_argument("file", type=Path)
    export = commands.add_parser("export-rules", help="Save the attribution rules to a CSV file")
    export.add_argument("file", type=Path)
    for verb, text in (("export", "Save"), ("import", "Load")):
        command = commands.add_parser(
            f"{verb}-config", help=f"{text} centers, sectors, operators and rules (JSON)"
        )
        command.add_argument("file", type=Path)

    commands.add_parser(
        "close-interrupted-imports", help="Close the FIC imports interrupted by a restart"
    )
    commands.add_parser("import-running", help="Exit with 0 if a FIC import is running")
    commands.add_parser("check-attribution", help="Attribution totals and digest, year by year")
    commands.add_parser("demo-load", help="Load the demo data")
    statement = commands.add_parser("demo-statement", help="Write the demo bank statement CSV")
    statement.add_argument("file", type=Path)
    commands.add_parser("demo-remove", help="Remove all the demo data")

    args = parser.parse_args()
    if args.command == "create-admin":
        create_admin(args.email, args.name)
    elif args.command == "generate-push-key":
        generate_push_key()
    elif args.command == "send-notifications":
        send_notifications()
    elif args.command == "send-dunning":
        send_automatic_dunning()
    elif args.command == "check-attribution":
        print_fingerprint()
    elif args.command == "demo-load":
        load_demo()
    elif args.command == "demo-statement":
        write_demo_statement(args.file)
    elif args.command == "demo-remove":
        remove_demo()
    elif args.command == "close-interrupted-imports":
        close_interrupted_imports()
    elif args.command == "import-running":
        import_running()
    elif args.command == "export-config":
        export_configuration(args.file)
    elif args.command == "import-config":
        import_configuration(args.file)
    elif args.command.startswith("import-"):
        import_file(args.command.removeprefix("import-"), args.file)
    elif args.command == "export-rules":
        with Session(get_engine()) as db:
            count = rules_io.export_rules(db, args.file)
        print(f"Rules saved: {count}.")


if __name__ == "__main__":
    main()
