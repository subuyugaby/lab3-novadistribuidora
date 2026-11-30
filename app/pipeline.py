"""Orquestación: mensajes -> modelo (interpretación) -> reglas del negocio -> mensaje al cliente."""
from __future__ import annotations

from datetime import datetime
from typing import Protocol

import mlflow

from app.datos import Datos
from app.interpretacion import Interpretacion
from app.llm import ResultadoLLM
from app.mensaje import redactar
from app.negocio import construir_pedido
from app.observabilidad import registrar_en_traza


class ClienteNoEncontrado(Exception):
    pass


class InterpreteProto(Protocol):
    modelo: str

    def interpretar(self, mensajes: list[str]) -> ResultadoLLM: ...


class Pipeline:
    def __init__(self, datos: Datos, interprete: InterpreteProto):
        self.datos = datos
        self.interprete = interprete

    @mlflow.trace(name="interpretar_pedido", span_type="CHAIN")
    def procesar(self, cliente_id: str, fecha_hora: datetime, mensajes: list[str]) -> tuple[dict, ResultadoLLM]:
        cliente = self.datos.clientes.get(cliente_id)
        if cliente is None:
            raise ClienteNoEncontrado(cliente_id)

        resultado = self.interprete.interpretar(mensajes)
        pedido = self._reglas(cliente_id, fecha_hora, resultado.interpretacion)
        respuesta = pedido.a_dict()
        respuesta["mensaje_cliente"] = redactar(self.datos, pedido, fecha_hora)

        registrar_en_traza(
            cliente_id=cliente_id, modelo=resultado.modelo, estado=pedido.estado,
            total=pedido.total, latencia_llm_s=round(resultado.latencia_s, 3),
            tokens_entrada=resultado.tokens_entrada, tokens_salida=resultado.tokens_salida,
            costo_usd=resultado.costo_usd,
        )
        return respuesta, resultado

    @mlflow.trace(name="reglas_negocio", span_type="PARSER")
    def _reglas(self, cliente_id: str, fecha_hora: datetime, interp: Interpretacion):
        return construir_pedido(self.datos, self.datos.clientes[cliente_id], fecha_hora, interp)
