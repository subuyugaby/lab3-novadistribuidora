"""Integración con MLflow: trazas por solicitud y tolerancia a fallas.

Si MLflow no responde, el trazado se desactiva y la API sigue atendiendo; un hilo revisa
periódicamente el servidor y vuelve a activar el trazado cuando regresa.
"""
from __future__ import annotations

import logging
import os
import threading
import time

# Evita que el cliente de MLflow bloquee las solicitudes con reintentos largos.
os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
os.environ.setdefault("MLFLOW_HTTP_REQUEST_TIMEOUT", "3")
os.environ.setdefault("MLFLOW_ENABLE_ASYNC_TRACE_LOGGING", "true")

import httpx  # noqa: E402
import mlflow  # noqa: E402

log = logging.getLogger("observabilidad")


class Observabilidad:
    def __init__(self, tracking_uri: str, experimento: str, intervalo_s: float = 10.0):
        self.tracking_uri = tracking_uri.rstrip("/")
        self.experimento = experimento
        self.intervalo_s = intervalo_s
        self.disponible = False
        self.motivo: str | None = "MLflow no verificado"
        self._configurado = False
        self._lock = threading.Lock()
        self._detener = threading.Event()
        mlflow.set_tracking_uri(self.tracking_uri)

    def verificar(self) -> bool:
        """Consulta /health de MLflow y activa o desactiva el trazado según el resultado."""
        try:
            r = httpx.get(f"{self.tracking_uri}/health", timeout=1.5)
            ok = r.status_code == 200
            motivo = None if ok else f"MLflow respondió {r.status_code}"
        except Exception as e:  # noqa: BLE001
            ok, motivo = False, f"MLflow no disponible en {self.tracking_uri} ({type(e).__name__})"

        with self._lock:
            if ok and not self._configurado:
                try:
                    mlflow.set_experiment(self.experimento)
                    mlflow.langchain.autolog()
                    self._configurado = True
                except Exception as e:  # noqa: BLE001
                    ok, motivo = False, f"No se pudo configurar MLflow: {type(e).__name__}"
            if ok:
                mlflow.tracing.enable()
            else:
                mlflow.tracing.disable()
            if ok != self.disponible:
                log.warning("MLflow %s", "disponible" if ok else f"no disponible: {motivo}")
            self.disponible, self.motivo = ok, motivo
        return ok

    def iniciar_monitor(self) -> None:
        self.verificar()

        def ciclo() -> None:
            while not self._detener.wait(self.intervalo_s):
                self.verificar()

        threading.Thread(target=ciclo, daemon=True, name="monitor-mlflow").start()

    def detener(self) -> None:
        self._detener.set()


def registrar_en_traza(**datos) -> None:
    """Agrega metadatos a la traza activa, si la hay. Nunca falla."""
    try:
        span = mlflow.get_current_active_span()
        if span is not None:
            span.set_attributes({k: v for k, v in datos.items() if v is not None})
        mlflow.update_current_trace(tags={k: str(v) for k, v in datos.items() if k in ("cliente_id", "modelo", "estado")})
    except Exception:  # noqa: BLE001
        pass
