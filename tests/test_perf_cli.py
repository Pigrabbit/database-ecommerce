import pytest

import perf.__main__ as cli


def test_before_with_indexes_applied_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    measured: list[int] = []
    monkeypatch.setattr(cli, "index_status", lambda: {"idx_cart_status": True})
    monkeypatch.setattr(cli, "measure", lambda *args, **kwargs: measured.append(1))
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--label", "before"])
    assert exit_info.value.code not in (0, None)
    assert measured == []


def test_after_with_indexes_missing_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "index_status", lambda: {"idx_cart_status": False})
    monkeypatch.setattr(cli, "measure", lambda *args, **kwargs: pytest.fail("measured"))
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--label", "after"])
    assert exit_info.value.code not in (0, None)


def test_parse_tasks() -> None:
    assert cli.parse_tasks("3, 8,12") == [3, 8, 12]
    assert cli.parse_tasks(None) == list(range(1, 14))
