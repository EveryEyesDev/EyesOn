import logging

from app import database


def test_unreachable_database_writes_the_reason_to_the_log(monkeypatch, caplog):
    # We simulate a database that refuses the connection, without a real
    # PostgreSQL: we replace the function that creates the engine.
    def engine_che_fallisce():
        raise OSError("connection refused")

    monkeypatch.setattr(database, "get_engine", engine_che_fallisce)

    with caplog.at_level(logging.WARNING):
        assert database.database_is_reachable() is False

    assert "connection refused" in caplog.text
