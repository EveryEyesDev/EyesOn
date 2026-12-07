import pytest

from app import cli


def test_create_admin_with_short_password_does_not_print_it(monkeypatch):
    # We simulate what the user types in the terminal.
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: "corta@")

    with pytest.raises(SystemExit) as exit_info:
        cli.create_admin("admin@esempio.it", "Admin")

    message = str(exit_info.value)
    assert "12" in message
    assert "corta@" not in message


def test_create_admin_stops_when_passwords_differ(monkeypatch):
    answers = iter(["prima-password-lunga", "seconda-password-lunga"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(answers))

    with pytest.raises(SystemExit) as exit_info:
        cli.create_admin("admin@esempio.it", "Admin")

    assert "do not match" in str(exit_info.value)
