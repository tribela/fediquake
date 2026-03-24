from pathlib import Path

import pytest


def test_default_config_path_uses_platformdirs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_user_config_dir(appname: str, appauthor: bool = False) -> str:
        assert appname == "fediquake"
        assert appauthor is False
        return str(tmp_path / "fediquake")

    monkeypatch.setattr("fediquake.config.user_config_dir", fake_user_config_dir)
    from fediquake.config import default_config_path

    assert default_config_path() == tmp_path / "fediquake" / "config.yaml"
