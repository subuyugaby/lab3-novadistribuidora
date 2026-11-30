"""Carga de los datos publicados (catálogo, clientes, escalas, historial, sinónimos)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


@dataclass(frozen=True)
class Producto:
    sku: str
    nombre: str
    categoria: str
    presentacion: str
    unidad_venta: str
    unidades_por_empaque: int
    precio: float
    disponible: bool
    sustituto_sku: str | None


@dataclass(frozen=True)
class Cliente:
    cliente_id: str
    nombre_tienda: str
    propietario: str
    dias_visita: tuple[int, ...]  # 0 = lunes … 6 = domingo
    limite_credito: float
    saldo_pendiente: float


@dataclass(frozen=True)
class Escala:
    categoria: str
    cantidad_minima: int
    descuento_pct: int


def _normalizar_dia(dia: str) -> int:
    d = dia.strip().lower().replace("miercoles", "miércoles").replace("sabado", "sábado")
    return DIAS_SEMANA.index(d)


class Datos:
    """Acceso en memoria a los archivos de datos. Solo lectura."""

    def __init__(self, datos_dir: Path):
        datos_dir = Path(datos_dir)
        prod = pd.read_parquet(datos_dir / "productos.parquet")
        self.productos: dict[str, Producto] = {}
        for r in prod.itertuples(index=False):
            sustituto = r.sustituto_sku if isinstance(r.sustituto_sku, str) and r.sustituto_sku else None
            self.productos[r.sku] = Producto(
                sku=r.sku, nombre=r.nombre, categoria=r.categoria, presentacion=r.presentacion,
                unidad_venta=r.unidad_venta, unidades_por_empaque=int(r.unidades_por_empaque),
                precio=float(r.precio), disponible=bool(r.disponible), sustituto_sku=sustituto,
            )

        sin = pd.read_parquet(datos_dir / "sinonimos.parquet")
        self.sinonimos: dict[str, list[str]] = {}
        for r in sin.itertuples(index=False):
            self.sinonimos.setdefault(r.sku, []).append(r.alias)

        esc = pd.read_parquet(datos_dir / "precios_escala.parquet")
        self.escalas: list[Escala] = [
            Escala(r.categoria, int(r.cantidad_minima), int(r.descuento_pct)) for r in esc.itertuples(index=False)
        ]

        cli = pd.read_parquet(datos_dir / "clientes.parquet")
        self.clientes: dict[str, Cliente] = {}
        for r in cli.itertuples(index=False):
            self.clientes[r.cliente_id] = Cliente(
                cliente_id=r.cliente_id, nombre_tienda=r.nombre_tienda, propietario=r.propietario,
                dias_visita=tuple(sorted(_normalizar_dia(d) for d in r.dias_visita.split(","))),
                limite_credito=float(r.limite_credito), saldo_pendiente=float(r.saldo_pendiente),
            )

        self.historial = pd.read_parquet(datos_dir / "historial_pedidos.parquet")

    def ultimo_pedido_entregado(self, cliente_id: str, hasta: date | None = None) -> list[tuple[str, int]]:
        """Líneas (sku, cantidad) del último pedido con estado 'entregado' del cliente."""
        h = self.historial
        h = h[(h["cliente_id"] == cliente_id) & (h["estado"] == "entregado")]
        if hasta is not None:
            h = h[h["fecha_entrega"].dt.date <= hasta]
        if h.empty:
            return []
        ultimo = h.sort_values(["fecha_entrega", "pedido_id"]).iloc[-1]["pedido_id"]
        lineas = h[h["pedido_id"] == ultimo].sort_values("sku")
        return [(r.sku, int(r.cantidad)) for r in lineas.itertuples(index=False)]
