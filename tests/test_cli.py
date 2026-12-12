from __future__ import annotations

import json
from pathlib import Path

import pytest

from vestige import cli
from vestige.config import extension_id

ROOT = Path(__file__).resolve().parents[1]
E_COMBINED = ROOT / "extensions" / "e_combined"


def test_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--version"])
    assert excinfo.value.code == 0
    assert "vestige" in capsys.readouterr().out


def test_no_arguments_opens_the_app(monkeypatch: pytest.MonkeyPatch) -> None:
    called: dict[str, object] = {}

    def fake_app(args):
        called.update(vars(args))
        return 0

    monkeypatch.setattr(cli, "cmd_app", fake_app)
    assert cli.main([]) == 0
    assert called["command"] == "app"
    assert called["host"] == "127.0.0.1"
    assert called["port"] == 8787
    assert called["no_window"] is False


def test_inspect_controlled_extension(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("VESTIGE_APP_DATA", str(tmp_path / "app-data"))
    assert cli.main(["inspect", str(E_COMBINED)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["name"] == "Vestige E - combined"
    assert payload["source_kind"] == "folder"
    assert payload["extension_id"] == extension_id("e_combined")
    assert payload["capabilities"]


def test_inspect_missing_source_returns_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("VESTIGE_APP_DATA", str(tmp_path / "app-data"))
    assert cli.main(["inspect", str(tmp_path / "does-not-exist")]) == 2
    assert "neither an existing folder" in capsys.readouterr().err


def test_scan_arguments_are_bounded() -> None:
    parser = cli.build_parser()
    args = parser.parse_args(["scan", str(E_COMBINED), "--limit", "4", "--headed", "--quiet"])
    assert args.source == str(E_COMBINED)
    assert args.limit == 4
    assert args.headed is True
    assert args.quiet is True
    assert args.browser == "playwright"
