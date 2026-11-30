import json
import os
from pathlib import Path

import pytest

from app.datos import Datos
from app.interpretacion import Interpretacion, Operacion
from app.llm import ResultadoLLM

DATOS_DIR = Path(os.getenv("DATOS_DIR", Path(__file__).resolve().parent.parent / "datos"))

if not (DATOS_DIR / "productos.parquet").exists():
    pytest.skip(f"No se encontraron los datos publicados en {DATOS_DIR}", allow_module_level=True)


@pytest.fixture(scope="session")
def datos() -> Datos:
    return Datos(DATOS_DIR)


def op(accion="agregar", texto="", skus=None, cantidad=None, unidad="unidad_venta", coincidencia=None) -> Operacion:
    skus = skus or []
    if coincidencia is None:
        coincidencia = {0: "no_existe", 1: "unica"}.get(len(skus), "ambigua")
        if accion == "lo_de_siempre":
            coincidencia = "no_aplica"
    return Operacion(accion=accion, texto=texto, coincidencia=coincidencia, skus=skus, cantidad=cantidad, unidad=unidad)


def interp(*ops, contiene_pedido=True) -> Interpretacion:
    return Interpretacion(contiene_pedido=contiene_pedido, operaciones=list(ops))


class InterpreteFalso:
    """Doble del modelo: devuelve una interpretación fija y registra las llamadas."""

    modelo = "falso/modelo"

    def __init__(self, interpretacion: Interpretacion | None = None, error: Exception | None = None):
        self.interpretacion = interpretacion or interp(op(texto="kola 600", skus=["B01"], cantidad=2))
        self.error = error
        self.llamadas = 0

    def interpretar(self, mensajes):
        self.llamadas += 1
        if self.error:
            raise self.error
        return ResultadoLLM(self.interpretacion, self.modelo, 0.01, 10, 5, 0.0)


def casos_dev():
    ruta = Path(__file__).resolve().parent.parent / "ejemplos" / "mensajes_dev.jsonl"
    if not ruta.exists():
        return {}
    return {c["id"]: c for c in map(json.loads, ruta.read_text(encoding="utf-8").splitlines()) if c}
