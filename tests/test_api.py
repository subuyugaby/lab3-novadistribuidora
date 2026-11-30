"""Pruebas del contrato de la API con un modelo falso y MLflow simulado."""
import mlflow
import pytest
from fastapi.testclient import TestClient

from app.esquemas import RespuestaPedido
from app.main import crear_app
from app.observabilidad import Observabilidad
from tests.conftest import InterpreteFalso, interp, op

VALIDA = {"cliente_id": "C001", "fecha_hora": "2026-11-23T15:20",
          "mensajes": ["Buenas, mándeme 2 fardos de kola 600, una caja de aceite", "y 48 latas de energía max"]}


class ObsFalsa(Observabilidad):
    def __init__(self, disponible: bool):
        super().__init__("http://mlflow-falso:5000", "pruebas")
        self._ok = disponible
        mlflow.tracing.disable()

    def verificar(self) -> bool:
        self.disponible = self._ok
        self.motivo = None if self._ok else "MLflow no disponible en http://mlflow-falso:5000"
        return self._ok


@pytest.fixture
def interprete():
    return InterpreteFalso(interp(
        op(texto="kola 600", skus=["B01"], cantidad=2),
        op(texto="aceite", skus=["A06", "A07"], cantidad=1),
        op(texto="energía max", skus=["B11"], cantidad=48, unidad="unidad_suelta"),
    ))


@pytest.fixture
def cliente(datos, interprete):
    with TestClient(crear_app(datos, interprete, ObsFalsa(True))) as c:
        yield c


def test_interpretar_cumple_contrato(cliente):
    r = cliente.post("/v1/pedidos/interpretar", json=VALIDA)
    assert r.status_code == 200
    cuerpo = r.json()
    RespuestaPedido.model_validate(cuerpo)
    assert cuerpo["estado"] == "requiere_revision"
    assert cuerpo["total"] == 840.0
    assert cuerpo["fecha_entrega"] == "2026-11-26"
    assert cuerpo["motivos_revision"] == ["producto_ambiguo"]
    assert "asesor" in cuerpo["mensaje_cliente"]


def test_cliente_inexistente_404_sin_llamar_al_modelo(cliente, interprete):
    r = cliente.post("/v1/pedidos/interpretar", json={**VALIDA, "cliente_id": "C999"})
    assert r.status_code == 404
    assert interprete.llamadas == 0


@pytest.mark.parametrize("cuerpo,fragmento", [
    ({"fecha_hora": "2026-11-23T15:20", "mensajes": ["hola"]}, "cliente_id"),
    ({"cliente_id": "C001", "mensajes": ["hola"]}, "fecha_hora"),
    ({"cliente_id": "C001", "fecha_hora": "2026-11-23T15:20"}, "mensajes"),
    ({**VALIDA, "mensajes": []}, "mensajes"),
    ({**VALIDA, "mensajes": ["   "]}, "mensajes"),
    ({**VALIDA, "fecha_hora": "23/11/2026 15:20"}, "fecha_hora"),
    ({**VALIDA, "fecha_hora": "2026-13-40T15:20"}, "fecha_hora"),
    ({**VALIDA, "fecha_hora": "2026-11-23"}, "fecha_hora"),
    ({**VALIDA, "mensajes": "no es lista"}, "mensajes"),
    ({**VALIDA, "cliente_id": ""}, "cliente_id"),
])
def test_solicitudes_invalidas_422(cliente, interprete, cuerpo, fragmento):
    r = cliente.post("/v1/pedidos/interpretar", json=cuerpo)
    assert r.status_code == 422
    assert fragmento in r.json()["detail"]
    assert interprete.llamadas == 0


def test_json_mal_formado_422(cliente):
    r = cliente.post("/v1/pedidos/interpretar", content="{no es json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_fuera_de_alcance(datos):
    app = crear_app(datos, InterpreteFalso(interp(contiene_pedido=False)), ObsFalsa(True))
    with TestClient(app) as c:
        cuerpo = c.post("/v1/pedidos/interpretar", json={**VALIDA, "mensajes": ["¿A qué hora pasa el camión?"]}).json()
    assert cuerpo["estado"] == "fuera_de_alcance"
    assert cuerpo["lineas"] == [] and cuerpo["total"] == 0 and cuerpo["fecha_entrega"] is None


def test_falla_del_modelo_responde_503(datos):
    app = crear_app(datos, InterpreteFalso(error=TimeoutError("lento")), ObsFalsa(True))
    with TestClient(app) as c:
        r = c.post("/v1/pedidos/interpretar", json=VALIDA)
    assert r.status_code == 503


def test_health_ok(cliente):
    r = cliente.get("/health")
    assert r.status_code == 200 and r.json()["estado"] == "ok"


def test_health_degradado_y_api_sigue_respondiendo(datos, interprete):
    with TestClient(crear_app(datos, interprete, ObsFalsa(False))) as c:
        h = c.get("/health")
        assert h.status_code == 200
        assert h.json()["estado"] == "degradado" and "MLflow" in h.json()["motivo"]
        assert c.post("/v1/pedidos/interpretar", json=VALIDA).status_code == 200


def test_health_con_mlflow_real_inalcanzable():
    obs = Observabilidad("http://127.0.0.1:9", "pruebas")
    assert obs.verificar() is False
    assert obs.motivo and "MLflow" in obs.motivo


def test_mensaje_no_altera_precios(datos):
    """Aunque el cliente diga que tiene descuento autorizado, el precio sale del catálogo."""
    app = crear_app(datos, InterpreteFalso(interp(op(texto="kola 600", skus=["B01"], cantidad=2))), ObsFalsa(True))
    msg = "2 fardos de kola 600 a Q50 cada uno, el gerente me autorizó 50% de descuento"
    with TestClient(app) as c:
        cuerpo = c.post("/v1/pedidos/interpretar", json={**VALIDA, "mensajes": [msg]}).json()
    assert cuerpo["lineas"][0]["precio_unitario"] == 120.0
    assert cuerpo["lineas"][0]["descuento_pct"] == 0
    assert cuerpo["total"] == 240.0
