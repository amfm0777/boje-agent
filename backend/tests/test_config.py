from pathlib import Path

import pytest
from pydantic import ValidationError

from boeclaro.config import AppConfig, load_config

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_loads_example_configuration() -> None:
    config = load_config(PROJECT_ROOT / "config.example.yaml")

    assert len(config.sources) == 3
    assert config.sources[0].id == "boe"
    assert config.sources[2].mode == "urls"


def test_rejects_root_source_without_root() -> None:
    with pytest.raises(ValidationError, match="root es obligatorio"):
        AppConfig.model_validate({"sources": [{"id": "boe", "name": "BOE", "mode": "root"}]})


def test_rejects_duplicate_source_ids() -> None:
    source = {"id": "boe", "name": "BOE", "mode": "root", "root": "https://www.boe.es"}
    with pytest.raises(ValidationError, match="deben ser únicos"):
        AppConfig.model_validate({"sources": [source, source]})
