"""Contrato del servicio (Anexo): solicitudes y respuestas validadas con Pydantic."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Motivo = Literal["producto_ambiguo", "producto_no_existe", "agotado_sin_sustituto", "cantidad_no_convertible"]
MotivoRevision = Literal[
    "producto_ambiguo", "producto_no_existe", "agotado_sin_sustituto", "cantidad_no_convertible", "credito_excedido"
]


class SolicitudPedido(BaseModel):
    cliente_id: str = Field(min_length=1, max_length=20, examples=["C001"])
    fecha_hora: str = Field(description="AAAA-MM-DDTHH:MM, hora de Guatemala", examples=["2026-11-23T15:20"])
    mensajes: list[str] = Field(min_length=1, max_length=30)

    @field_validator("cliente_id")
    @classmethod
    def _cliente(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("cliente_id no puede estar vacío")
        return v

    @field_validator("fecha_hora")
    @classmethod
    def _fecha(cls, v: str) -> str:
        try:
            datetime.strptime(v, "%Y-%m-%dT%H:%M")
        except ValueError:
            raise ValueError("fecha_hora debe tener el formato AAAA-MM-DDTHH:MM (por ejemplo 2026-11-23T15:20)") from None
        return v

    @field_validator("mensajes")
    @classmethod
    def _mensajes(cls, v: list[str]) -> list[str]:
        if any(not isinstance(m, str) or not m.strip() for m in v):
            raise ValueError("los mensajes no pueden estar vacíos")
        if any(len(m) > 4000 for m in v):
            raise ValueError("cada mensaje debe tener como máximo 4000 caracteres")
        return v

    def recibido(self) -> datetime:
        return datetime.strptime(self.fecha_hora, "%Y-%m-%dT%H:%M")


class Linea(BaseModel):
    sku: str
    cantidad: int = Field(gt=0)
    precio_unitario: float
    descuento_pct: int
    subtotal: float


class Sustitucion(BaseModel):
    sku_solicitado: str
    sku_entregado: str
    cantidad: int


class Pendiente(BaseModel):
    motivo: Motivo
    texto: str
    opciones: list[str]


class RespuestaPedido(BaseModel):
    cliente_id: str
    estado: Literal["confirmado", "requiere_revision", "fuera_de_alcance"]
    lineas: list[Linea]
    total: float
    fecha_entrega: str | None
    sustituciones: list[Sustitucion]
    pendientes: list[Pendiente]
    motivos_revision: list[MotivoRevision]
    mensaje_cliente: str


class Salud(BaseModel):
    estado: Literal["ok", "degradado"]
    motivo: str | None = None
    modelo: str | None = None
