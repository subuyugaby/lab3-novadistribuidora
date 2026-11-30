"""Reglas del negocio (politicas.md) implementadas con código determinista.

Recibe la interpretación del modelo y produce el pedido: líneas, precios, descuentos,
sustituciones, pendientes, crédito, fecha de entrega y estado. Nada de lo que diga el
mensaje puede alterar precios, descuentos ni condiciones: solo se usan los datos.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.datos import Cliente, Datos
from app.interpretacion import Interpretacion, Operacion

HORA_CORTE = time(14, 0)
DOCENA = 12


def redondear(valor: Decimal | float) -> float:
    """Redondeo a 2 decimales, mitad hacia arriba."""
    return float(Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def descuento_pct(datos: Datos, categoria: str, cantidad: int) -> int:
    """Mayor porcentaje de la escala de la categoría cuyo mínimo se alcanza."""
    aplicables = [e.descuento_pct for e in datos.escalas if e.categoria == categoria and cantidad >= e.cantidad_minima]
    return max(aplicables, default=0)


def subtotal(cantidad: int, precio: float, desc_pct: int) -> float:
    valor = Decimal(cantidad) * Decimal(str(precio)) * (Decimal(100) - Decimal(desc_pct)) / Decimal(100)
    return redondear(valor)


def fecha_entrega(cliente: Cliente, recibido: datetime) -> date:
    """Primera visita de la ruta posterior a la fecha de recepción (14:00 o después cuenta como el día siguiente)."""
    base = recibido.date()
    if recibido.time() >= HORA_CORTE:
        base += timedelta(days=1)
    dia = base + timedelta(days=1)
    for _ in range(7):
        if dia.weekday() in cliente.dias_visita:
            return dia
        dia += timedelta(days=1)
    raise ValueError(f"El cliente {cliente.cliente_id} no tiene días de visita")


def a_unidades_venta(cantidad: float | None, unidad: str, unidades_por_empaque: int) -> int | None:
    """Convierte la cantidad pedida a unidades de venta. None si la conversión no es exacta."""
    if cantidad is None:
        return 1
    if unidad == "docena":
        sueltas = Decimal(str(cantidad)) * DOCENA
    elif unidad == "unidad_suelta":
        sueltas = Decimal(str(cantidad))
    else:
        venta = Decimal(str(cantidad))
        return int(venta) if venta > 0 and venta == venta.to_integral_value() else None
    if sueltas <= 0:
        return None
    venta, resto = divmod(sueltas, Decimal(unidades_por_empaque))
    if resto != 0 or venta <= 0:
        return None
    return int(venta)


@dataclass
class Pedido:
    cliente_id: str
    estado: str
    lineas: list[dict] = field(default_factory=list)
    total: float = 0.0
    fecha_entrega: str | None = None
    sustituciones: list[dict] = field(default_factory=list)
    pendientes: list[dict] = field(default_factory=list)
    motivos_revision: list[str] = field(default_factory=list)

    def a_dict(self) -> dict:
        return {
            "cliente_id": self.cliente_id,
            "estado": self.estado,
            "lineas": self.lineas,
            "total": self.total,
            "fecha_entrega": self.fecha_entrega,
            "sustituciones": self.sustituciones,
            "pendientes": self.pendientes,
            "motivos_revision": self.motivos_revision,
        }


class _Pendientes:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def agregar(self, motivo: str, texto: str, opciones: list[str]) -> None:
        clave = (motivo, tuple(opciones))
        if motivo != "producto_no_existe" and any((p["motivo"], tuple(p["opciones"])) == clave for p in self.items):
            return
        if motivo == "producto_no_existe" and any(
            p["motivo"] == motivo and p["texto"].lower() == texto.lower() for p in self.items
        ):
            return
        self.items.append({"motivo": motivo, "texto": texto, "opciones": list(opciones)})

    def quitar_sku(self, sku: str) -> None:
        self.items = [p for p in self.items if not (p["motivo"] == "cantidad_no_convertible" and p["opciones"] == [sku])]


def _skus_validos(datos: Datos, op: Operacion) -> list[str]:
    vistos: list[str] = []
    for s in op.skus:
        s = s.strip().upper()
        if s in datos.productos and s not in vistos:
            vistos.append(s)
    return vistos


def construir_pedido(datos: Datos, cliente: Cliente, recibido: datetime, interp: Interpretacion) -> Pedido:
    solicitado: dict[str, int] = {}  # sku solicitado -> cantidad en unidades de venta (orden de aparición)
    pendientes = _Pendientes()

    for op in interp.operaciones:
        if op.accion == "lo_de_siempre":
            habitual = datos.ultimo_pedido_entregado(cliente.cliente_id, hasta=recibido.date())
            if not habitual:
                pendientes.agregar("producto_ambiguo", op.texto or "lo de siempre", [])
            for sku, cant in habitual:
                solicitado[sku] = solicitado.get(sku, 0) + cant
            continue

        skus = _skus_validos(datos, op)

        if op.accion == "quitar":
            for s in skus:
                solicitado.pop(s, None)
                pendientes.quitar_sku(s)
            continue

        texto = op.texto.strip() or "producto"
        if op.coincidencia == "no_existe" or not skus:
            pendientes.agregar("producto_no_existe", texto, [])
            continue
        if len(skus) > 1:
            pendientes.agregar("producto_ambiguo", texto, skus)
            continue

        sku = skus[0]
        producto = datos.productos[sku]
        cantidad = a_unidades_venta(op.cantidad, op.unidad, producto.unidades_por_empaque)
        if cantidad is None:
            if op.accion == "corregir":
                solicitado.pop(sku, None)
            pendientes.agregar("cantidad_no_convertible", texto, [sku])
            continue
        if op.accion == "corregir":
            solicitado[sku] = cantidad
            pendientes.quitar_sku(sku)
        else:
            solicitado[sku] = solicitado.get(sku, 0) + cantidad

    # Disponibilidad y sustitutos
    entregar: dict[str, int] = {}
    sustituciones: list[dict] = []
    for sku, cant in solicitado.items():
        if cant <= 0:
            continue
        p = datos.productos[sku]
        if p.disponible:
            entregar[sku] = entregar.get(sku, 0) + cant
            continue
        sust = datos.productos.get(p.sustituto_sku) if p.sustituto_sku else None
        if sust is not None and sust.disponible:
            entregar[sust.sku] = entregar.get(sust.sku, 0) + cant
            sustituciones.append({"sku_solicitado": sku, "sku_entregado": sust.sku, "cantidad": cant})
        else:
            pendientes.agregar("agotado_sin_sustituto", p.nombre, [sku])

    if not entregar and not pendientes.items:
        return Pedido(cliente_id=cliente.cliente_id, estado="fuera_de_alcance")

    lineas = []
    for sku, cant in entregar.items():
        p = datos.productos[sku]
        d = descuento_pct(datos, p.categoria, cant)
        lineas.append({
            "sku": sku, "cantidad": cant, "precio_unitario": p.precio,
            "descuento_pct": d, "subtotal": subtotal(cant, p.precio, d),
        })
    total = redondear(sum(Decimal(str(l["subtotal"])) for l in lineas))

    motivos: list[str] = []
    for p in pendientes.items:
        if p["motivo"] not in motivos:
            motivos.append(p["motivo"])
    if Decimal(str(cliente.saldo_pendiente)) + Decimal(str(total)) > Decimal(str(cliente.limite_credito)):
        motivos.append("credito_excedido")

    estado = "requiere_revision" if motivos else "confirmado"
    return Pedido(
        cliente_id=cliente.cliente_id,
        estado=estado,
        lineas=lineas,
        total=total,
        fecha_entrega=fecha_entrega(cliente, recibido).isoformat(),
        sustituciones=sustituciones,
        pendientes=pendientes.items,
        motivos_revision=motivos,
    )
