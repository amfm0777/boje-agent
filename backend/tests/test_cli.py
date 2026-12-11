from typer.testing import CliRunner

from boeclaro.cli import app


def test_worker_es_un_subcomando() -> None:
    result = CliRunner().invoke(app, ["worker", "--help"])

    assert result.exit_code == 0
    assert "cola" in result.output
