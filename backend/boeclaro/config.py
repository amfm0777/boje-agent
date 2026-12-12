"""Carga y validación de la configuración YAML de la aplicación."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApiSourceConfig(StrictModel):
    enabled: bool = False
    sumario_url: str | None = None


class CrawlConfig(StrictModel):
    max_depth: int = Field(default=3, ge=0)
    allow_patterns: list[str] = Field(default_factory=list)
    deny_patterns: list[str] = Field(default_factory=list)
    same_domain_only: bool = True


class SourceConfig(StrictModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    mode: Literal["root", "urls", "api"]
    root: HttpUrl | None = None
    urls: list[HttpUrl] = Field(default_factory=list)
    api: ApiSourceConfig | None = None
    crawl: CrawlConfig = Field(default_factory=CrawlConfig)
    # Cómo se descubren los PDF en modo root/api: None = sumario si api.enabled, si no rastreo.
    discovery: Literal["boe_api", "boja", "crawl"] | None = None
    schedule: str | None = None

    @model_validator(mode="after")
    def validate_discovery_mode(self) -> SourceConfig:
        if self.mode == "root" and self.root is None:
            raise ValueError("root es obligatorio cuando mode es 'root'")
        if self.mode == "urls" and not self.urls:
            raise ValueError("urls debe contener al menos una URL cuando mode es 'urls'")
        if self.mode == "api" and (
            self.api is None or not self.api.enabled or self.api.sumario_url is None
        ):
            raise ValueError("mode 'api' requiere api.enabled y api.sumario_url")
        if self.discovery == "boe_api" and (self.api is None or self.api.sumario_url is None):
            raise ValueError("discovery 'boe_api' requiere api.sumario_url")
        if self.discovery in ("boja", "crawl") and self.root is None:
            raise ValueError(f"discovery '{self.discovery}' requiere root")
        return self

    @property
    def discovery_strategy(self) -> Literal["boe_api", "boja", "crawl", "urls"]:
        if self.mode == "urls":
            return "urls"
        if self.discovery is not None:
            return self.discovery
        if self.api is not None and self.api.enabled and self.api.sumario_url:
            return "boe_api"
        return "crawl"


class CrawlerConfig(StrictModel):
    user_agent: str = "BOEBOJAClaro/0.1"
    respect_robots_txt: bool = True
    rate_limit_rps: float = Field(default=1, gt=0)
    timeout_s: int = Field(default=30, gt=0)
    max_pdf_mb: int = Field(default=50, gt=0)
    retries: int = Field(default=3, ge=0)


class LlmConfig(StrictModel):
    provider: Literal["anthropic", "openai_compatible"] = "anthropic"
    model: str = "claude-sonnet-5-5"
    base_url: HttpUrl | None = None
    api_key_env: str = "ANTHROPIC_API_KEY"
    max_input_tokens: int = Field(default=150_000, gt=0)
    max_output_tokens: int = Field(default=16_000, gt=0)
    max_attempts: int = Field(default=3, ge=1)
    # Solo para openai_compatible: los modelos actuales de Claude rechazan temperature.
    temperature: float = Field(default=0.2, ge=0, le=2)
    # Solo openai_compatible: json_schema (Gemini, OpenAI, Ollama) o json_object (Groq y otros
    # que no aceptan esquema; el esquema va entonces en el prompt y se valida igual).
    response_format: Literal["json_schema", "json_object"] = "json_schema"
    # Solo openai_compatible: reintentos ante 429/5xx (límites de los planes gratuitos).
    rate_limit_retries: int = Field(default=4, ge=0)
    # Solo para anthropic: profundidad de razonamiento (None = la del modelo).
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None

    @model_validator(mode="after")
    def validate_base_url(self) -> LlmConfig:
        if self.provider == "openai_compatible" and self.base_url is None:
            raise ValueError("base_url es obligatorio con provider 'openai_compatible'")
        return self


class EmbeddingsConfig(StrictModel):
    provider: Literal["local", "openai_compatible"] = "local"
    model: str = "intfloat/multilingual-e5-base"
    dim: int = Field(default=768, gt=0)


class SummaryConfig(StrictModel):
    reading_level: Literal["calle", "tecnico"] = "calle"
    max_points: int = Field(default=8, gt=0)
    include_fields: list[str] = Field(
        default_factory=lambda: [
            "que_es",
            "a_quien_afecta",
            "que_cambia",
            "plazos",
            "cuantias",
            "entrada_en_vigor",
        ]
    )


class StorageConfig(StrictModel):
    path: Path = Path("data/store")


class AppConfig(StrictModel):
    sources: list[SourceConfig] = Field(min_length=1)
    crawler: CrawlerConfig = Field(default_factory=CrawlerConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    llm: LlmConfig = Field(default_factory=LlmConfig)
    embeddings: EmbeddingsConfig = Field(default_factory=EmbeddingsConfig)
    summary: SummaryConfig = Field(default_factory=SummaryConfig)

    @model_validator(mode="after")
    def validate_unique_source_ids(self) -> AppConfig:
        source_ids = [source.id for source in self.sources]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("los id de sources deben ser únicos")
        return self


def load_config(config_path: str | Path | None = None) -> AppConfig:
    """Carga el YAML indicado o el definido en CONFIG_PATH."""
    path = Path(config_path or os.environ.get("CONFIG_PATH", "config.yaml"))
    with path.open(encoding="utf-8") as config_file:
        raw_config = yaml.safe_load(config_file)
    if not isinstance(raw_config, dict):
        raise ValueError(f"La configuración de {path} debe ser un objeto YAML")
    return AppConfig.model_validate(raw_config)
