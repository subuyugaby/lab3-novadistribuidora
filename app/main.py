"""API FastAPI: POST /v1/pedidos/interpretar y GET /health."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import cargar_config
from app.datos import Datos
from app.esquemas import RespuestaPedido, Salud, SolicitudPedido
from app.observabilidad import Observabilidad
from app.pipeline import ClienteNoEncontrado, InterpreteProto, Pipeline

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("api")


def crear_app(datos: Datos | None = None, interprete: InterpreteProto | None = None,
              observabilidad: Observabilidad | None = None) -> FastAPI:
    """Crea la aplicación. Los parámetros permiten inyectar dobles de prueba (sin modelo ni MLflow)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        cfg = cargar_config()
        d = datos or Datos(cfg.datos_dir)
        if interprete is None:
            from app.llm import Interprete
            i = Interprete(d, cfg.modelo, cfg.openrouter_api_key, cfg.openrouter_base_url,
                           cfg.temperatura, cfg.timeout_llm)
        else:
            i = interprete
        obs = observabilidad or Observabilidad(cfg.mlflow_tracking_uri, cfg.mlflow_experimento)
        if observabilidad is None:
            obs.iniciar_monitor()
        app.state.pipeline = Pipeline(d, i)
        app.state.obs = obs
        yield
        obs.detener()

    app = FastAPI(title="NovaDistribuidora · Toma de pedidos", version="1.0.0", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def validacion(_: Request, exc: RequestValidationError):
        errores = []
        for e in exc.errors():
            campo = ".".join(str(p) for p in e.get("loc", []) if p != "body") or "body"
            errores.append(f"{campo}: {e.get('msg')}")
        return JSONResponse(status_code=422, content={"detail": "Solicitud inválida. " + "; ".join(errores),
                                                      "errores": errores})

    @app.post("/v1/pedidos/interpretar", response_model=RespuestaPedido)
    async def interpretar(sol: SolicitudPedido, request: Request):
        pipeline: Pipeline = request.app.state.pipeline
        try:
            respuesta, _ = await run_in_threadpool(pipeline.procesar, sol.cliente_id, sol.recibido(), sol.mensajes)
        except ClienteNoEncontrado:
            return JSONResponse(status_code=404, content={"detail": f"Cliente {sol.cliente_id} no existe"})
        except Exception as e:  # noqa: BLE001 - falla del modelo o del proveedor
            log.exception("Error al interpretar el pedido")
            return JSONResponse(status_code=503, content={
                "detail": f"No se pudo interpretar el pedido con el modelo de lenguaje ({type(e).__name__}). "
                          "Intente de nuevo."})
        return respuesta

    @app.get("/health", response_model=Salud)
    async def health(request: Request):
        obs: Observabilidad = request.app.state.obs
        ok = await run_in_threadpool(obs.verificar)
        modelo = getattr(request.app.state.pipeline.interprete, "modelo", None)
        if ok:
            return Salud(estado="ok", modelo=modelo)
        return Salud(estado="degradado", motivo=obs.motivo, modelo=modelo)

    return app


app = crear_app()
