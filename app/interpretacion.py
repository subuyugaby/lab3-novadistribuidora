"""Esquema de la salida estructurada que produce el modelo.

El modelo SOLO interpreta el texto: qué productos se mencionan, con qué cantidad y unidad,
y qué operación se pide (agregar, corregir, quitar, "lo de siempre"). No calcula precios,
descuentos, fechas, disponibilidad ni crédito: eso lo hace `negocio.py`.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Operacion(BaseModel):
    accion: Literal["agregar", "corregir", "quitar", "lo_de_siempre"] = Field(
        description=(
            "agregar: el cliente pide un producto (si lo vuelve a pedir, se suma). "
            "corregir: el cliente corrige explícitamente la cantidad de un producto ya pedido "
            "('no, mejor que sean 5', 'corrijo: son 8'); la cantidad indicada reemplaza a la anterior. "
            "quitar: el cliente pide eliminar un producto ('sin las papalinas', 'quíteme la sal'). "
            "lo_de_siempre: el cliente pide su pedido habitual ('lo de siempre', 'lo mismo de la otra vez')."
        )
    )
    texto: str = Field(
        default="",
        description="Fragmento del mensaje que nombra el producto, tal como lo escribió el cliente "
        "(sin la cantidad). Vacío para lo_de_siempre.",
    )
    coincidencia: Literal["unica", "ambigua", "no_existe", "no_aplica"] = Field(
        description=(
            "unica: el texto corresponde a exactamente un sku del catálogo. "
            "ambigua: puede corresponder a más de un sku (falta marca, sabor o presentación). "
            "no_existe: la distribuidora no vende ese producto. "
            "no_aplica: solo para lo_de_siempre."
        )
    )
    skus: list[str] = Field(
        default_factory=list,
        description="unica: [el sku]. ambigua: todos los sku posibles. no_existe / no_aplica: [].",
    )
    cantidad: float | None = Field(
        default=None,
        description="Número indicado por el cliente (convierta palabras a número: 'dos' -> 2, "
        "'una docena' -> 1 con unidad docena, 'media docena' -> 0.5 con unidad docena). "
        "null si no dice cantidad.",
    )
    unidad: Literal["unidad_venta", "unidad_suelta", "docena"] = Field(
        default="unidad_venta",
        description=(
            "unidad_venta: el cliente habla de fardos, cajas, displays, quintales, paquetes de venta, "
            "o no dice la unidad. unidad_suelta: habla de botellas, latas, bolsas, bolsitas, sobres, "
            "rollos, unidades o piezas individuales. docena: habla de docenas."
        ),
    )


class Interpretacion(BaseModel):
    contiene_pedido: bool = Field(
        description="false si los mensajes no piden productos (consultas, saludos, agradecimientos, reclamos)."
    )
    operaciones: list[Operacion] = Field(
        default_factory=list,
        description="Operaciones en el orden en que aparecen en los mensajes.",
    )
