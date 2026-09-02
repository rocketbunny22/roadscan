import sys

from roadscan import cli


def test_demo_does_not_write_to_real_history(monkeypatch, capsys) -> None:
    class UnexpectedHistory:
        def __init__(self, *_: object) -> None:
            raise AssertionError("Demo must not open real scan history")

    monkeypatch.setattr(cli, "ScanHistory", UnexpectedHistory)
    monkeypatch.setattr(sys, "argv", ["roadscan", "demo"])
    assert cli.main() == 0
    assert "Recorded vehicle session" in capsys.readouterr().out


def test_expected_cli_error_has_no_traceback(monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli, "_main", lambda: (_ for _ in ()).throw(ValueError("bad input")))
    assert cli.main() == 2
    captured = capsys.readouterr()
    assert captured.err == "roadscan: bad input\n"
