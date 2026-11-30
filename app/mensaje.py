"""Mensaje de confirmación para el cliente, generado con plantilla a partir del pedido calculado.

Se arma con código (no con el modelo) para que siempre sea coherente con las líneas, la fecha y
el estado, y para que ningún texto del cliente pueda inyectarse en la respuesta.
"""
from __future__ import annotations

from datetime import date, datetime

from app.datos import DIAS_SEMANA, Datos
from app.negocio import Pedido

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
PLURAL = {"fardo": "fardos", "caja": "cajas", "display": "displays", "quintal": "quintales"}


def _saludo(recibido: datetime) -> str:
    if recibido.hour < 12:
        return "¡Buenos días!"
    if recibido.hour < 19:
        return "¡Buenas tardes!"
    return "¡Buenas noches!"


def _unir(partes: list[str]) -> str:
    if len(partes) <= 1:
        return "".join(partes)
    return ", ".join(partes[:-1]) + " y " + partes[-1]


def _fecha_texto(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{DIAS_SEMANA[d.weekday()]} {d.day} de {MESES[d.month - 1]}"


def redactar(datos: Datos, pedido: Pedido, recibido: datetime) -> str:
    saludo = _saludo(recibido)
    if pedido.estado == "fuera_de_alcance":
        return f"{saludo} Gracias por escribirnos. No identificamos un pedido en su mensaje; un asesor le responderá en breve."

    partes = [saludo]
    if pedido.lineas:
        items = []
        for l in pedido.lineas:
            p = datos.productos[l["sku"]]
            unidad = p.unidad_venta if l["cantidad"] == 1 else PLURAL.get(p.unidad_venta, p.unidad_venta + "s")
            items.append(f"{l['cantidad']} {unidad} de {p.nombre}")
        partes.append(f"Recibimos su pedido: {_unir(items)}. Total: Q{pedido.total:,.2f}.")
    else:
        partes.append("Recibimos su mensaje.")

    for s in pedido.sustituciones:
        pedido_nombre = datos.productos[s["sku_solicitado"]].nombre
        entregado = datos.productos[s["sku_entregado"]].nombre
        partes.append(f"{pedido_nombre} está agotado; le enviamos {entregado} en su lugar.")

    avisos = []
    for p in pedido.pendientes:
        if p["motivo"] == "producto_ambiguo":
            avisos.append(f"qué producto desea en \"{p['texto']}\"")
        elif p["motivo"] == "producto_no_existe":
            avisos.append(f"\"{p['texto']}\", que no está en nuestro catálogo")
        elif p["motivo"] == "agotado_sin_sustituto":
            avisos.append(f"{p['texto']}, que está agotado")
        elif p["motivo"] == "cantidad_no_convertible":
            avisos.append(f"la cantidad de \"{p['texto']}\"")
    if avisos:
        partes.append(f"Un asesor le confirmará {_unir(avisos)}.")
    if "credito_excedido" in pedido.motivos_revision:
        partes.append("Un asesor confirmará el pedido porque supera su límite de crédito.")

    if pedido.lineas and pedido.fecha_entrega:
        prefijo = "Entrega estimada" if pedido.estado == "requiere_revision" else "Entrega"
        partes.append(f"{prefijo}: {_fecha_texto(pedido.fecha_entrega)}.")
    partes.append("¡Gracias!")
    return " ".join(partes)
