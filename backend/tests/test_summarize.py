"""M2: resumen con citas verificadas, con LLM simulado (y uno real marcado `llm`)."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from functools import cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import anthropic
import httpx
import pytest
from pydantic import BaseModel
from typer.testing import CliRunner

from boeclaro import cli
from boeclaro.agent.ingest import process_pdf
from boeclaro.agent.models import Document
from boeclaro.agent.summarize import PROMPT_VERSION, SummarizeError, Summarizer, split_chunks
from boeclaro.agent.summary_models import Cita, Resumen
from boeclaro.agent.verify import verify, verify_citation
from boeclaro.config import AppConfig, LlmConfig, SummaryConfig
from boeclaro.llm.anthropic import FALLBACK_BETA, AnthropicClient
from boeclaro.llm.base import ChatMessage, InvalidOutputError, LlmError, LlmReply, LlmUsage
from boeclaro.llm.openai_compat import OpenAICompatClient
from boeclaro.storage import LocalStore

FIXTURES = Path(__file__).parent / "fixtures"
DOC_NAME = "BOE-A-2026-26020.pdf"


@cache
def document() -> Document:
    return process_pdf((FIXTURES / DOC_NAME).read_bytes(), name=DOC_NAME)


def paragraph_starting(prefix: str) -> tuple[str, str]:
    para = next(p for p in document().paragraphs if p.text.startswith(prefix))
    return para.anchor, para.text


def resumen_json(**overrides: Any) -> str:
    anchor, text = paragraph_starting("El volumen máximo")
    vigor_anchor, _ = paragraph_starting("La presente orden producirá efectos")
    data: dict[str, Any] = {
        "titulo_llano": "Nueva moneda de 2 euros dedicada a Mérida",
        "en_una_frase": "España emitirá una moneda conmemorativa de 2 euros.",
        "tipo": "otro",
        "a_quien_afecta": ["coleccionistas"],
        "puntos": [
            {
                "texto": "Se acuñarán como mucho 1,5 millones de monedas.",
                "citas": [{"ancla": anchor, "quote": text[:60]}],
            },
            {
                "texto": "Punto inventado con un ancla que no existe.",
                "citas": [{"ancla": "BOE-A-2026-26020#p99-1", "quote": "no existe"}],
            },
        ],
        "plazos": [],
        "cuantias": [],
        "entrada_en_vigor": {
            "fecha": None,
            "descripcion": "Desde el día siguiente a su publicación.",
            "citas": [{"ancla": vigor_anchor, "quote": "producirá efectos desde el día siguiente"}],
        },
    }
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


class FakeLlm:
    """Devuelve respuestas guionizadas y registra lo que recibe."""

    def __init__(self, replies: list[str | Exception]) -> None:
        self.replies = list(replies)
        self.calls: list[list[ChatMessage]] = []
        self.systems: list[str] = []

    @property
    def model(self) -> str:
        return "falso-1"

    def complete_json(
        self, *, system: str, messages: list[ChatMessage], schema: type[BaseModel]
    ) -> LlmReply:
        assert schema is Resumen
        self.calls.append(list(messages))
        self.systems.append(system)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return LlmReply(text=reply, model="falso-1", usage=LlmUsage(100, 20))


def summarizer(fake: FakeLlm, **llm: Any) -> Summarizer:
    return Summarizer(fake, LlmConfig.model_validate(llm), SummaryConfig())


def test_cita_a_ancla_inexistente_queda_sin_verificar() -> None:
    summary = summarizer(FakeLlm([resumen_json()])).run(document())
    by_text = {p.text: p for p in summary.points}

    assert by_text["Punto inventado con un ancla que no existe."].verified is False
    assert by_text["Se acuñarán como mucho 1,5 millones de monedas."].verified is True
    assert by_text["Desde el día siguiente a su publicación."].kind == "vigor"
    assert summary.unverified == 1
    assert summary.prompt_version == PROMPT_VERSION
    assert (summary.input_tokens, summary.output_tokens) == (100, 20)


def test_el_prompt_lleva_anclas_y_reglas() -> None:
    fake = FakeLlm([resumen_json()])
    summarizer(fake).run(document())
    user = fake.calls[0][0].content

    assert "[BOE-A-2026-26020#p2-5] Artículo 1. Acuerdo de emisión." in user
    assert "No inventes nada" in fake.systems[0]
    assert "máximo 25" in fake.systems[0]


def test_reintenta_con_el_error_si_el_json_no_valida() -> None:
    fake = FakeLlm(['{"titulo_llano": "incompleto"}', resumen_json()])
    summary = summarizer(fake).run(document())

    assert len(fake.calls) == 2
    retry = fake.calls[1]
    assert retry[1] == ChatMessage("assistant", '{"titulo_llano": "incompleto"}')
    assert "no cumple el esquema" in retry[2].content
    assert summary.input_tokens == 200


def test_reintenta_tras_salida_invalida_del_proveedor() -> None:
    fake = FakeLlm([InvalidOutputError("falta 'tipo'"), resumen_json()])

    assert summarizer(fake).run(document()).resumen.tipo == "otro"
    assert "falta 'tipo'" in fake.calls[1][-1].content


def test_se_rinde_tras_max_attempts() -> None:
    fake = FakeLlm(["no es json"] * 2)

    with pytest.raises(SummarizeError, match="2 intentos"):
        summarizer(fake, max_attempts=2).run(document())


def test_errores_del_proveedor_no_se_reintentan() -> None:
    fake = FakeLlm([LlmError("sin red"), resumen_json()])

    with pytest.raises(LlmError, match="sin red"):
        summarizer(fake).run(document())
    assert len(fake.calls) == 1


def test_documento_largo_usa_map_reduce() -> None:
    chunks = split_chunks(document().paragraphs, 900)
    fake = FakeLlm([resumen_json()] * (len(chunks) + 1))
    summary = summarizer(fake, max_input_tokens=3900).run(document())

    assert len(chunks) > 1
    assert summary.chunks == len(chunks)
    assert len(fake.calls) == len(chunks) + 1
    assert "fragmento 1 de" in fake.calls[0][0].content
    assert "resúmenes parciales" in fake.calls[-1][0].content
    covered = [p.anchor for chunk in chunks for p in chunk]
    assert covered == [p.anchor for p in document().paragraphs]


def test_verificacion_aproximada_de_citas() -> None:
    anchor, text = paragraph_starting("El volumen máximo")
    paragraphs = {p.anchor: p for p in document().paragraphs}

    exacta = verify_citation(Cita(ancla=anchor, quote=text[:50]), paragraphs)
    con_erratas = verify_citation(
        Cita(ancla=anchor, quote="El volumen maximo de monedas que se acunen"), paragraphs
    )
    ajena = verify_citation(Cita(ancla=anchor, quote="ayudas al alquiler para jóvenes"), paragraphs)

    assert exacta.valid and exacta.score == 100
    assert con_erratas.valid
    assert not ajena.valid


def test_punto_sin_citas_no_se_verifica() -> None:
    resumen = Resumen.model_validate_json(
        resumen_json(puntos=[{"texto": "Sin respaldo", "citas": []}], entrada_en_vigor=None)
    )

    assert [p.verified for p in verify(resumen, document().paragraphs)] == [False]


# ---------- Proveedores ----------


def anthropic_stub(**response: Any) -> tuple[anthropic.Anthropic, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    usage = SimpleNamespace(input_tokens=50, output_tokens=10)
    defaults: dict[str, Any] = {
        "stop_reason": "end_turn",
        "stop_details": None,
        "model": "claude-sonnet-5-5",
        "usage": usage,
        "parsed_output": Resumen.model_validate_json(resumen_json()),
    }

    def parse(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        return SimpleNamespace(**{**defaults, **response})

    stub = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    return cast(anthropic.Anthropic, stub), calls


def test_anthropic_usa_salida_estructurada_y_fallback() -> None:
    stub, calls = anthropic_stub()
    client = AnthropicClient(LlmConfig(effort="medium"), client=stub)

    reply = client.complete_json(
        system="sys", messages=[ChatMessage("user", "hola")], schema=Resumen
    )

    sent = calls[0]
    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["output_format"] is Resumen
    assert sent["fallbacks"] == "default" and sent["betas"] == [FALLBACK_BETA]
    assert sent["output_config"] == {"effort": "medium"}
    assert "temperature" not in sent
    assert Resumen.model_validate_json(reply.text).tipo == "otro"
    assert reply.usage == LlmUsage(50, 10)


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ({"stop_reason": "refusal", "stop_details": SimpleNamespace(category="cyber")}, "declinó"),
        ({"stop_reason": "max_tokens"}, "truncada"),
    ],
)
def test_anthropic_errores_de_parada(response: dict[str, Any], message: str) -> None:
    stub, _ = anthropic_stub(**response)

    with pytest.raises(LlmError, match=message):
        AnthropicClient(LlmConfig(), client=stub).complete_json(
            system="s", messages=[ChatMessage("user", "x")], schema=Resumen
        )


def openai_client(
    handler: Callable[[httpx.Request], httpx.Response],
    sleeps: list[float] | None = None,
    **overrides: Any,
) -> OpenAICompatClient:
    config = LlmConfig.model_validate(
        {
            "provider": "openai_compatible",
            "model": "qwen",
            "base_url": "http://localhost:11434/v1",
            **overrides,
        }
    )
    return OpenAICompatClient(
        config,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=(sleeps if sleeps is not None else []).append,
    )


def ok_reply() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": resumen_json()}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        },
    )


def test_openai_compatible_esquema_sin_refs() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return ok_reply()

    openai_client(handler).complete_json(
        system="sys", messages=[ChatMessage("user", "hola")], schema=Resumen
    )
    schema_text = json.dumps(seen["body"]["response_format"]["json_schema"]["schema"])
    assert "$ref" not in schema_text and "$defs" not in schema_text
    assert "ancla" in schema_text  # las definiciones anidadas siguen ahí


def test_openai_compatible_modo_json_object_pone_esquema_en_prompt() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return ok_reply()

    openai_client(handler, response_format="json_object").complete_json(
        system="sys", messages=[ChatMessage("user", "hola")], schema=Resumen
    )
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert "titulo_llano" in seen["body"]["messages"][0]["content"]


def test_openai_compatible_reintenta_429_con_retry_after() -> None:
    calls: list[int] = []
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "7"}, text="cuota")
        return ok_reply()

    openai_client(handler, sleeps).complete_json(
        system="sys", messages=[ChatMessage("user", "hola")], schema=Resumen
    )
    assert len(calls) == 3 and sleeps == [7.0, 7.0]


def test_openai_compatible_429_persistente_da_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="cuota")

    with pytest.raises(LlmError, match="429"):
        openai_client(handler, rate_limit_retries=1).complete_json(
            system="sys", messages=[ChatMessage("user", "hola")], schema=Resumen
        )


def test_load_dotenv_no_pisa_y_no_expone_valores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from boeclaro.envfile import load_dotenv

    env = tmp_path / ".env"
    env.write_text('# c\nNUEVA_CLAVE="abc"\nYA_DEFINIDA=nuevo\nVACIA=\n', encoding="utf-8")
    monkeypatch.delenv("NUEVA_CLAVE", raising=False)
    monkeypatch.setenv("YA_DEFINIDA", "original")
    assert load_dotenv(env) == ["NUEVA_CLAVE"]
    assert os.environ["NUEVA_CLAVE"] == "abc"
    assert os.environ["YA_DEFINIDA"] == "original"
    monkeypatch.delenv("NUEVA_CLAVE")


def test_openai_compatible_envia_esquema_y_temperatura() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "qwen",
                "choices": [{"message": {"content": resumen_json()}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 3},
            },
        )

    reply = openai_client(handler).complete_json(
        system="sys", messages=[ChatMessage("user", "hola")], schema=Resumen
    )

    assert seen["url"] == "http://localhost:11434/v1/chat/completions"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert seen["body"]["temperature"] == 0.2
    assert seen["body"]["response_format"]["type"] == "json_schema"
    assert reply.usage == LlmUsage(7, 3)


def test_openai_compatible_requiere_base_url() -> None:
    with pytest.raises(ValueError, match="base_url es obligatorio"):
        LlmConfig(provider="openai_compatible")


# ---------- CLI ----------


def test_cli_summarize_guarda_y_no_repite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store_path = tmp_path / "store"
    LocalStore(store_path).save(document(), (FIXTURES / DOC_NAME).read_bytes())
    config = tmp_path / "config.yaml"
    config.write_text(
        "sources:\n  - {id: boe, name: BOE, mode: root, root: 'https://www.boe.es/'}\n"
        f"storage:\n  path: '{store_path.as_posix()}'\n",
        encoding="utf-8",
    )
    fake = FakeLlm([resumen_json()])

    def factory(cfg: AppConfig) -> FakeLlm:
        return fake

    monkeypatch.setattr(cli, "client_factory", factory)
    runner = CliRunner()
    args = ["summarize", "--doc", "BOE-A-2026-26020", "--config", str(config)]

    first = runner.invoke(cli.app, args)
    second = runner.invoke(cli.app, args)

    assert first.exit_code == 0, first.output
    assert "2/3 puntos verificados" in first.output
    assert "✗ [punto] Punto inventado" in first.output
    assert "ya resumido" in second.output
    stored = LocalStore(store_path).get_summary("BOE-A-2026-26020")
    assert stored is not None and stored.unverified == 1


# ---------- LLM real ----------


@pytest.mark.llm
@pytest.mark.skipif(
    not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("BOECLARO_LLM_TESTS")),
    reason="Define ANTHROPIC_API_KEY (o BOECLARO_LLM_TESTS=1 con `ant auth login`)",
)
def test_resumen_real_de_una_fixture() -> None:
    llm = LlmConfig(effort="low")
    summary = Summarizer(AnthropicClient(llm), llm, SummaryConfig()).run(document())

    assert summary.points
    assert sum(p.verified for p in summary.points) >= len(summary.points) / 2


def test_cli_import_summary_verifica_y_guarda(tmp_path: Path) -> None:
    from boeclaro.agent.ingest import ingest_file

    store_dir = tmp_path / "store"
    store = LocalStore(store_dir)
    doc_id = ingest_file(store, FIXTURES / "BOE-A-2026-26040.pdf").doc_id
    document = store.get(doc_id)
    assert document is not None
    para = next(p for p in document.paragraphs if len(p.text.split()) > 8)
    quote = " ".join(para.text.split()[:8])
    resumen = {
        "titulo_llano": "Prueba",
        "en_una_frase": "Prueba de importación.",
        "tipo": "nombramiento",
        "a_quien_afecta": ["nadie"],
        "puntos": [
            {"texto": "Bien citado", "citas": [{"ancla": para.anchor, "quote": quote}]},
            {"texto": "Inventado", "citas": [{"ancla": f"{doc_id}#p9-9", "quote": "no existe"}]},
        ],
        "plazos": [],
        "cuantias": [],
        "entrada_en_vigor": None,
    }
    file = tmp_path / "resumen.json"
    file.write_text(json.dumps(resumen), encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(
        json.dumps(
            {
                "sources": [
                    {"id": "x", "name": "X", "mode": "urls", "urls": ["https://x.es/a.pdf"]}
                ],
                "storage": {"path": str(store_dir)},
            }
        ),
        encoding="utf-8",
    )
    args = ["import-summary", "--doc", doc_id, "--file", str(file), "--config", str(config)]
    result = CliRunner().invoke(cli.app, args)
    assert result.exit_code == 0, result.output
    assert "1/2 puntos verificados" in result.output
    saved = store.get_summary(doc_id)
    assert saved is not None and saved.model.startswith("manual")
    assert [p.verified for p in saved.points] == [True, False]
    again = CliRunner().invoke(cli.app, ["reprocess", "--doc", doc_id, "--config", str(config)])
    assert again.exit_code == 0, again.output
    assert "resumen reverificado: 1/2 puntos" in again.output
