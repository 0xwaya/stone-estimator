"""API key hashing and the management CLI. Plaintext keys exist only in memory."""

from pathlib import Path

from sqlalchemy import select

from stone_estimator.config import get_settings
from stone_estimator.db import (
    Base,
    create_tenant,
    dispose_engine,
    make_engine,
    make_session_factory,
    open_tenant_session,
)
from stone_estimator.db.models import ApiKeyRow
from stone_estimator.db.session import get_session_factory
from stone_estimator.keys import (
    find_active_key,
    generate_api_key,
    hash_api_key,
    issue_api_key,
    main,
    parse_api_key,
    revoke_api_key,
)


def test_parse_rejects_malformed_keys() -> None:
    assert parse_api_key("sek.tenant-a." + "a" * 32) == "tenant-a"
    for bad in (
        "",
        "sek",
        "sek.tenant-a",
        "sek.tenant-a.short",
        "sek.tenant a." + "a" * 32,
        "other.tenant-a." + "a" * 32,
        "sek.." + "a" * 32,
    ):
        assert parse_api_key(bad) is None, bad


def test_hash_is_not_the_key_and_keys_differ() -> None:
    first = generate_api_key("tenant-a")
    second = generate_api_key("tenant-a")
    assert first != second
    digest = hash_api_key(first)
    assert digest != first
    assert len(digest) == 64
    assert first not in digest


def test_cli_prints_key_once_and_revoke_hides_it(tmp_path: Path, monkeypatch, capsys) -> None:
    url = f"sqlite:///{tmp_path / 'keys.db'}"
    monkeypatch.setenv("STONE_ESTIMATOR_DATABASE_URL", url)
    get_settings.cache_clear()
    dispose_engine()
    engine = make_engine(url)
    Base.metadata.create_all(engine)
    with open_tenant_session(make_session_factory(engine), "tenant-a") as session:
        create_tenant(session, "tenant-a", "Tenant A")
    engine.dispose()
    try:
        assert main(["create", "--tenant", "missing", "--name", "nope"]) == 1
        assert capsys.readouterr().out == ""

        assert main(["create", "--tenant", "tenant-a", "--name", "laptop"]) == 0
        captured = capsys.readouterr()
        raw = captured.out.strip()
        assert raw.startswith("sek.tenant-a.")
        assert captured.out.count(raw) == 1
        assert raw not in captured.err
        assert "will not be shown again" in captured.err
        assert raw.encode() not in Path(tmp_path / "keys.db").read_bytes()

        factory = get_session_factory()
        with open_tenant_session(factory, "tenant-a") as session:
            row = session.scalar(select(ApiKeyRow))
            assert row is not None
            assert row.key_hash == hash_api_key(raw)
            assert row.name == "laptop"
            assert raw not in row.key_hash
            assert find_active_key(session, raw) is not None
            key_id = row.id

        assert main(["revoke", "--tenant", "tenant-a", "--key-id", str(key_id)]) == 0
        revoked = capsys.readouterr()
        assert revoked.out == ""
        assert raw not in revoked.err
        with open_tenant_session(factory, "tenant-a") as session:
            assert find_active_key(session, raw) is None
            assert revoke_api_key(session, "tenant-a", key_id).revoked_at is not None
    finally:
        dispose_engine()
        get_settings.cache_clear()


def test_issue_and_lookup_stay_inside_the_bound_tenant() -> None:
    engine = make_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    with open_tenant_session(factory, "tenant-a") as session:
        create_tenant(session, "tenant-a", "A")
        _row, raw = issue_api_key(session, "tenant-a", "desk")
    with open_tenant_session(factory, "tenant-b") as session:
        create_tenant(session, "tenant-b", "B")
        assert find_active_key(session, raw) is None
    with open_tenant_session(factory, "tenant-a") as session:
        assert find_active_key(session, raw) is not None
    engine.dispose()
