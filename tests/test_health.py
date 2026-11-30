from pathlib import Path

from fastapi.testclient import TestClient

from cryptomus_ai import __version__
from cryptomus_ai.config import Settings
from cryptomus_ai.main import create_app


def test_health_reports_mode_and_creates_database(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")

    with TestClient(create_app(settings)) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "mode": "paper", "version": __version__}
    assert (tmp_path / "data" / "bot.db").exists()
    assert (tmp_path / "logs" / "bot.jsonl").exists()
