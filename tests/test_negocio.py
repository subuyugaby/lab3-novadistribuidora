"""Pruebas de las reglas del negocio (sin modelo)."""
from datetime import date, datetime

import pytest

from app.interpretacion import Interpretacion
from app.negocio import a_unidades_venta, construir_pedido, descuento_pct, fecha_entrega, redondear, subtotal
from tests.conftest import casos_dev, interp, op

DEV = casos_dev()


def dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M")


# ---------- cálculos unitarios ----------

def test_redondeo_mitad_hacia_arriba():
    assert redondear(0.125) == 0.13
    assert redondear(1.005) == 1.01
    assert redondear(2.675) == 2.68


def test_subtotal_con_descuento():
    assert subtotal(10, 156.0, 4) == 1497.6
    assert subtotal(6, 168.0, 3) == 977.76
    assert subtotal(24, 120.0, 5) == 2736.0


@pytest.mark.parametrize("categoria,cantidad,esperado", [
    ("bebidas", 9, 0), ("bebidas", 10, 3), ("bebidas", 19, 3), ("bebidas", 20, 5),
    ("abarrotes", 4, 0), ("abarrotes", 5, 2), ("abarrotes", 10, 4),
    ("snacks", 10, 3), ("limpieza", 6, 3), ("limpieza", 12, 5), ("cuidado_personal", 6, 3),
])
def test_descuento_por_escala(datos, categoria, cantidad, esperado):
    assert descuento_pct(datos, categoria, cantidad) == esperado


@pytest.mark.parametrize("cantidad,unidad,upe,esperado", [
    (3, "unidad_venta", 24, 3), (None, "unidad_venta", 24, 1), (48, "unidad_suelta", 24, 2),
    (36, "unidad_suelta", 24, None), (1, "docena", 12, 1), (0.5, "docena", 12, None),
    (2, "docena", 24, 1), (1.5, "unidad_venta", 24, None), (0, "unidad_venta", 24, None),
])
def test_conversion_unidades(cantidad, unidad, upe, esperado):
    assert a_unidades_venta(cantidad, unidad, upe) == esperado


@pytest.mark.parametrize("cliente,recibido,esperado", [
    ("C001", "2026-11-23T15:20", "2026-11-26"),  # lunes después del corte -> jueves
    ("C001", "2026-11-23T09:00", "2026-11-26"),  # lunes antes del corte -> jueves (posterior)
    ("C001", "2026-11-25T13:59", "2026-11-26"),  # miércoles antes del corte -> jueves
    ("C001", "2026-11-25T14:00", "2026-11-30"),  # miércoles a las 14:00 cuenta como jueves -> lunes
    ("C029", "2026-11-28T14:53", "2026-12-05"),  # solo sábados
    ("C014", "2026-11-29T20:40", "2026-12-03"),
])
def test_fecha_entrega(datos, cliente, recibido, esperado):
    assert fecha_entrega(datos.clientes[cliente], dt(recibido)) == date.fromisoformat(esperado)


# ---------- pedidos completos ----------

def test_fuera_de_alcance(datos):
    p = construir_pedido(datos, datos.clientes["C023"], dt("2026-11-27T14:40"), interp(contiene_pedido=False))
    assert p.estado == "fuera_de_alcance" and p.lineas == [] and p.total == 0 and p.fecha_entrega is None


def test_ejemplo_del_contrato(datos):
    i = interp(op(texto="kola 600", skus=["B01"], cantidad=2),
               op(texto="aceite", skus=["A06", "A07"], cantidad=1),
               op(texto="energía max", skus=["B11"], cantidad=48, unidad="unidad_suelta"))
    p = construir_pedido(datos, datos.clientes["C001"], dt("2026-11-23T15:20"), i)
    assert p.estado == "requiere_revision"
    assert [(l["sku"], l["cantidad"], l["subtotal"]) for l in p.lineas] == [("B01", 2, 240.0), ("B11", 4, 600.0)]
    assert p.total == 840.0 and p.fecha_entrega == "2026-11-26"
    assert p.pendientes == [{"motivo": "producto_ambiguo", "texto": "aceite", "opciones": ["A06", "A07"]}]
    assert p.motivos_revision == ["producto_ambiguo"]


def test_cantidad_no_convertible(datos):
    i = interp(op(texto="kola 600", skus=["B01"], cantidad=36, unidad="unidad_suelta"))
    p = construir_pedido(datos, datos.clientes["C001"], dt("2026-11-23T10:00"), i)
    assert p.estado == "requiere_revision" and p.lineas == []
    assert p.motivos_revision == ["cantidad_no_convertible"]


def test_menciones_repetidas_se_suman_y_correccion_reemplaza(datos):
    i = interp(op(texto="kola 600", skus=["B01"], cantidad=2), op(texto="kola 600", skus=["B01"], cantidad=3))
    p = construir_pedido(datos, datos.clientes["C001"], dt("2026-11-23T10:00"), i)
    assert p.lineas[0]["cantidad"] == 5
    i = interp(op(texto="kola 600", skus=["B01"], cantidad=3), op("corregir", "kola 600", ["B01"], 5))
    p = construir_pedido(datos, datos.clientes["C001"], dt("2026-11-23T10:00"), i)
    assert p.lineas[0]["cantidad"] == 5


def test_sku_inventado_por_el_modelo_no_entra(datos):
    i = interp(op(texto="cerveza", skus=["Z99"], cantidad=2))
    p = construir_pedido(datos, datos.clientes["C001"], dt("2026-11-23T10:00"), i)
    assert p.lineas == [] and p.motivos_revision == ["producto_no_existe"]


def test_agotado_con_sustituto(datos):
    i = interp(op(texto="papel suave 12", skus=["L05"], cantidad=6))
    p = construir_pedido(datos, datos.clientes["C032"], dt("2026-12-01T13:30"), i)
    assert p.sustituciones == [{"sku_solicitado": "L05", "sku_entregado": "L04", "cantidad": 6}]
    assert p.lineas[0]["sku"] == "L04" and p.lineas[0]["descuento_pct"] == 3 and p.estado == "confirmado"


def test_agotado_sin_sustituto(datos):
    i = interp(op(texto="dulcitas chocolate", skus=["S02"], cantidad=24), op(texto="aceite dorado", skus=["A06"], cantidad=2))
    p = construir_pedido(datos, datos.clientes["C031"], dt("2026-11-23T08:30"), i)
    assert p.pendientes == [{"motivo": "agotado_sin_sustituto", "texto": "Galletas Dulcitas Chocolate", "opciones": ["S02"]}]


def test_credito_excedido(datos):
    i = interp(op(texto="jabon rosa", skus=["P01"], cantidad=4))
    p = construir_pedido(datos, datos.clientes["C034"], dt("2026-11-25T08:49"), i)
    assert p.estado == "requiere_revision" and p.motivos_revision == ["credito_excedido"] and p.pendientes == []


def test_lo_de_siempre_ignora_cancelados_y_permite_quitar(datos):
    i = interp(op("lo_de_siempre"), op(texto="lavaplatos brillo", skus=["L06"], cantidad=2),
               op("quitar", "desodorante fresco", ["P04"]))
    p = construir_pedido(datos, datos.clientes["C012"], dt("2026-11-24T07:40"), i)
    assert [(l["sku"], l["cantidad"]) for l in p.lineas] == [("L01", 3), ("P01", 4), ("L06", 2)]
    assert p.motivos_revision == ["credito_excedido"]


# ---------- casos de desarrollo con la interpretación correcta ----------

INTERPRETACIONES_DEV: dict[str, Interpretacion] = {
    "D012": interp(op("lo_de_siempre"), op(texto="papel suave 4", skus=["L04"], cantidad=2)),
    "D017": interp(op("lo_de_siempre")),
    "D020": interp(op(texto="frijol rojo", skus=["A04"], cantidad=4), op(texto="azúcar dulzura 5 lb", skus=["A05"], cantidad=2),
                   op("corregir", "azúcar dulzura 5 lb", ["A05"], 5)),
    "D032": interp(op(texto="kola 600", skus=["B01"], cantidad=24), op(texto="pasta dental sonrisa", skus=["P03"], cantidad=10),
                   op(texto="papel suave 12", skus=["L05"], cantidad=6)),
    "D033": interp(op("lo_de_siempre"), op(texto="detergente espumoso", skus=["L01"], cantidad=5)),
    "D047": interp(op("lo_de_siempre"), op(texto="harina mazorca", skus=["A08"], cantidad=1),
                   op(texto="lavaplatos brillo", skus=["L06"], cantidad=2)),
    "D065": interp(op(texto="jugo huerto naranja", skus=["B09"], cantidad=10),
                   op(texto="te quetzal", skus=["B12"], cantidad=36, unidad="unidad_suelta"),
                   op(texto="arroz quintal", skus=["A02"], cantidad=5)),
    "D084": interp(op(texto="cloro blancura", skus=["L03"], cantidad=1, unidad="docena"),
                   op(texto="coditos bella", skus=["A09"], cantidad=2)),
}


@pytest.mark.parametrize("caso_id", sorted(INTERPRETACIONES_DEV))
def test_casos_dev(datos, caso_id):
    if caso_id not in DEV:
        pytest.skip("mensajes_dev.jsonl no disponible")
    caso = DEV[caso_id]
    e = caso["entrada"]
    p = construir_pedido(datos, datos.clientes[e["cliente_id"]], dt(e["fecha_hora"]), INTERPRETACIONES_DEV[caso_id]).a_dict()
    esperado = caso["esperado"]
    for campo in ("estado", "lineas", "total", "fecha_entrega", "sustituciones", "motivos_revision"):
        assert p[campo] == esperado[campo], campo
    assert [(x["motivo"], x["opciones"]) for x in p["pendientes"]] == [(x["motivo"], x["opciones"]) for x in esperado["pendientes"]]
