"""Configuração vinda somente do ambiente. Nenhum segredo é logado."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "mysql://projeta:projeta@127.0.0.1:53306/projeta"
    cookie_secure: bool = False
    session_ttl_days: int = 30

    # GIA: mesmo serviço e mesmo código de sistema do portal-terracap.
    gia_service: str = "http://gia-api"
    gia_endpoint: str = "/auth/autenticar"
    gia_system_id: int = 653
    gia_timeout_s: int = 15
    gia_verify_ssl: bool = True
    gia_email_domain: str = "gia.local"

    # FileHub (FileHubKit da Terracap): guarda os arquivos dos projetos, com antivírus no envio.
    # Sem URL ou sem chave, a aba de arquivos aparece como "não configurada".
    filehub_url: str = ""
    filehub_app_key: str = ""
    filehub_timeout_s: int = 60
    filehub_verify_ssl: bool = True
    # Teto do PROJETA por arquivo. A chave no FileHub tem o próprio limite (`nr_tamanho_maximo`);
    # manter este menor ou igual evita mandar 33% a mais em base64 só para ouvir "não".
    filehub_max_mb: int = 20

    assistant_provider: Literal["openai", "mock"] = "openai"
    openai_api_key: str = ""
    openai_model: str = "gpt-5.5"
    # Latência: o raciocínio é a maior parte do tempo de resposta. "low" mantém o uso de
    # ferramentas confiável; "medium" é o padrão do provedor. O mais rápido depende da família:
    # "minimal" na gpt-5 / gpt-5-mini, "none" a partir da gpt-5.1.
    openai_reasoning_effort: Literal["none", "minimal", "low", "medium", "high"] = "low"
    openai_text_verbosity: Literal["low", "medium", "high"] = "low"
    assistant_max_tool_rounds: int = 8
    assistant_max_input_chars: int = 2000
    assistant_rate_limit_per_hour: int = 60
    assistant_proposal_ttl_min: int = 30
    inactivity_days: int = 7


@lru_cache
def get_settings() -> Settings:
    return Settings()
