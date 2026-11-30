"""Configuración leída de variables de entorno (.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

RAIZ = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    openrouter_api_key: str
    openrouter_base_url: str
    modelo: str
    temperatura: float
    timeout_llm: float
    datos_dir: Path
    mlflow_tracking_uri: str
    mlflow_experimento: str


def cargar_config() -> Config:
    return Config(
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", ""),
        openrouter_base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
        modelo=os.getenv("MODELO", "openai/gpt-4.1-mini"),
        temperatura=float(os.getenv("TEMPERATURA", "0")),
        timeout_llm=float(os.getenv("TIMEOUT_LLM", "60")),
        datos_dir=Path(os.getenv("DATOS_DIR", str(RAIZ / "datos"))),
        mlflow_tracking_uri=os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000"),
        mlflow_experimento=os.getenv("MLFLOW_EXPERIMENTO", "novadistribuidora-pedidos"),
    )
