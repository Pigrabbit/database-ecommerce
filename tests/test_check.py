import pytest

from generator.check import run


def boom() -> tuple[bool, str]:
    raise ConnectionError("store down")


def test_report_and_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    assert run([("ok", lambda: (True, "fine")), ("down", boom), ("bad", lambda: (False, "too few"))]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("PASS  ok") and out[0].endswith("fine")
    assert out[1].startswith("FAIL  down") and "ConnectionError: store down" in out[1]
    assert out[2].startswith("FAIL  bad")
    assert out[-1] == "1 passed, 2 failed"


def test_all_pass_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert run([("ok", lambda: (True, ""))]) == 0
