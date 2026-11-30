"""Evaluación reproducible en MLflow: corre los casos (publicados + propios) con uno o más modelos,
califica cada respuesta con código y compara calidad, latencia y costo.

Uso:
    python -m evaluacion.evaluar                         # modelos de MODELOS_EVAL o MODELO del .env
    python -m evaluacion.evaluar --modelos openai/gpt-4.1-mini,google/gemini-2.5-flash-lite
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault("MLFLOW_GENAI_EVAL_MAX_WORKERS", "4")
os.environ.setdefault("GIT_PYTHON_REFRESH", "quiet")

import mlflow  # noqa: E402
from mlflow.genai.scorers import scorer  # noqa: E402

from app.config import RAIZ, cargar_config  # noqa: E402
from app.datos import Datos  # noqa: E402
from app.llm import Interprete  # noqa: E402
from app.pipeline import Pipeline  # noqa: E402

CASOS = [RAIZ / "ejemplos" / "mensajes_dev.jsonl", RAIZ / "evaluacion" / "casos_propios.jsonl"]
EVIDENCIA = RAIZ / "evidencia"


def cargar_casos() -> list[dict]:
    casos = []
    for ruta in CASOS:
        if not ruta.exists():
            print(f"Aviso: no se encontró {ruta}")
            continue
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            if linea.strip():
                c = json.loads(linea)
                c["origen"] = ruta.stem
                casos.append(c)
    return casos


# ---------------- calificadores (código) ----------------

def _lineas(x):
    return sorted((l["sku"], l["cantidad"], round(l["precio_unitario"], 2), l["descuento_pct"], round(l["subtotal"], 2))
                  for l in x.get("lineas", []))


def _pendientes(x):
    return sorted((p["motivo"], tuple(sorted(p.get("opciones", [])))) for p in x.get("pendientes", []))


def _sust(x):
    return sorted((s["sku_solicitado"], s["sku_entregado"], s["cantidad"]) for s in x.get("sustituciones", []))


def _esp(expectations) -> dict:
    return expectations.get("pedido_esperado", expectations)


def _ok(outputs) -> bool:
    return isinstance(outputs, dict) and "estado" in outputs


@scorer
def estado(outputs, expectations) -> bool:
    return _ok(outputs) and outputs["estado"] == _esp(expectations)["estado"]


@scorer
def lineas(outputs, expectations) -> bool:
    return _ok(outputs) and _lineas(outputs) == _lineas(_esp(expectations))


@scorer
def total(outputs, expectations) -> bool:
    return _ok(outputs) and abs(outputs["total"] - _esp(expectations)["total"]) < 0.005


@scorer
def fecha_entrega(outputs, expectations) -> bool:
    return _ok(outputs) and outputs["fecha_entrega"] == _esp(expectations)["fecha_entrega"]


@scorer
def motivos_revision(outputs, expectations) -> bool:
    return _ok(outputs) and sorted(outputs["motivos_revision"]) == sorted(_esp(expectations)["motivos_revision"])


@scorer
def pendientes(outputs, expectations) -> bool:
    return _ok(outputs) and _pendientes(outputs) == _pendientes(_esp(expectations))


@scorer
def sustituciones(outputs, expectations) -> bool:
    return _ok(outputs) and _sust(outputs) == _sust(_esp(expectations))


@scorer
def pedido_exacto(outputs, expectations) -> bool:
    """El pedido completo coincide con el esperado (todas las calificaciones anteriores)."""
    return all(f(outputs, expectations) for f in (
        estado, lineas, total, fecha_entrega, motivos_revision, pendientes, sustituciones))


@scorer
def mensaje_coherente(outputs, expectations) -> bool:
    """El mensaje al cliente avisa de la revisión cuando corresponde y no la menciona cuando no."""
    if not _ok(outputs):
        return False
    msg = outputs.get("mensaje_cliente", "").lower()
    if outputs["estado"] == "requiere_revision":
        return "asesor" in msg
    return "asesor" not in msg or outputs["estado"] == "fuera_de_alcance"


CALIFICADORES = [estado, lineas, total, fecha_entrega, motivos_revision, pendientes, sustituciones,
                 pedido_exacto, mensaje_coherente]


def percentil(valores: list[float], p: float) -> float:
    if not valores:
        return 0.0
    v = sorted(valores)
    k = (len(v) - 1) * p
    f = int(k)
    c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def evaluar_modelo(modelo: str, casos: list[dict], datos: Datos, cfg) -> dict:
    interprete = Interprete(datos, modelo, cfg.openrouter_api_key, cfg.openrouter_base_url, cfg.temperatura, cfg.timeout_llm)
    pipeline = Pipeline(datos, interprete)
    medidas: dict[str, dict] = {}

    def predecir(caso_id: str, cliente_id: str, fecha_hora: str, mensajes: list[str]) -> dict:
        inicio = time.perf_counter()
        try:
            respuesta, r = pipeline.procesar(cliente_id, datetime.strptime(fecha_hora, "%Y-%m-%dT%H:%M"), mensajes)
            medidas[caso_id] = {"latencia_s": time.perf_counter() - inicio, "costo_usd": r.costo_usd or 0.0,
                                "tokens_entrada": r.tokens_entrada, "tokens_salida": r.tokens_salida, "error": "",
                                "salida": respuesta}
            return respuesta
        except Exception as e:  # noqa: BLE001
            medidas[caso_id] = {"latencia_s": time.perf_counter() - inicio, "costo_usd": 0.0,
                                "tokens_entrada": 0, "tokens_salida": 0, "error": f"{type(e).__name__}: {e}",
                                "salida": {"error": str(e)}}
            return {"error": str(e)}

    datos_eval = [{
        "inputs": {"caso_id": c["id"], **c["entrada"]},
        "expectations": {"pedido_esperado": c["esperado"]},
        "tags": {"tipo": c["tipo"], "origen": c["origen"]},
    } for c in casos]

    nombre = modelo.replace("/", "_")
    with mlflow.start_run(run_name=f"eval-{nombre}") as run:
        mlflow.log_params({"modelo": modelo, "temperatura": cfg.temperatura, "n_casos": len(casos),
                           "arquitectura": "1 llamada LLM (salida estructurada) + reglas en código"})
        resultado = mlflow.genai.evaluate(data=datos_eval, predict_fn=predecir, scorers=CALIFICADORES)

        lat = [m["latencia_s"] for m in medidas.values()]
        costo_total = sum(m["costo_usd"] for m in medidas.values())
        resumen = {
            "modelo": modelo,
            **{f"{s.name}": round(resultado.metrics.get(f"{s.name}/mean", 0.0), 4) for s in CALIFICADORES},
            "latencia_p50_s": round(statistics.median(lat), 3) if lat else 0,
            "latencia_p95_s": round(percentil(lat, 0.95), 3),
            "latencia_media_s": round(statistics.mean(lat), 3) if lat else 0,
            "costo_total_usd": round(costo_total, 6),
            "costo_por_pedido_usd": round(costo_total / max(len(medidas), 1), 6),
            "tokens_entrada_medio": round(statistics.mean(m["tokens_entrada"] for m in medidas.values()), 1),
            "tokens_salida_medio": round(statistics.mean(m["tokens_salida"] for m in medidas.values()), 1),
            "errores": sum(1 for m in medidas.values() if m["error"]),
            "run_id": run.info.run_id,
        }
        mlflow.log_metrics({k: v for k, v in resumen.items() if isinstance(v, (int, float))})

        # Detalle por caso (mismas funciones de calificación, aplicadas a las salidas guardadas)
        filas = []
        for c in casos:
            m = medidas.get(c["id"], {})
            det = {"caso_id": c["id"], "tipo": c["tipo"], "origen": c["origen"],
                   **{k: (round(v, 6) if isinstance(v, float) else v) for k, v in m.items() if k != "salida"}}
            esp = {"pedido_esperado": c["esperado"]}
            for s_ in CALIFICADORES:
                det[s_.name] = bool(s_(outputs=m.get("salida"), expectations=esp))
            filas.append(det)
        ruta = EVIDENCIA / f"resultados_{nombre}.csv"
        if filas:
            with ruta.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
                w.writeheader()
                w.writerows(sorted(filas, key=lambda x: str(x["caso_id"])))
            mlflow.log_artifact(str(ruta))
    return resumen


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelos", default=os.getenv("MODELOS_EVAL", ""),
                        help="Modelos de OpenRouter separados por coma")
    parser.add_argument("--limite", type=int, default=0, help="Evaluar solo los primeros N casos")
    args = parser.parse_args()

    cfg = cargar_config()
    modelos = [m.strip() for m in (args.modelos or cfg.modelo).split(",") if m.strip()]
    datos = Datos(cfg.datos_dir)
    casos = cargar_casos()
    if args.limite:
        casos = casos[: args.limite]

    mlflow.set_tracking_uri(cfg.mlflow_tracking_uri)
    mlflow.set_experiment(f"{cfg.mlflow_experimento}-evaluacion")
    mlflow.langchain.autolog()
    EVIDENCIA.mkdir(exist_ok=True)

    resumenes = []
    for modelo in modelos:
        print(f"\n=== Evaluando {modelo} con {len(casos)} casos ===")
        resumen = evaluar_modelo(modelo, casos, datos, cfg)
        print(json.dumps(resumen, indent=2, ensure_ascii=False))
        resumenes.append(resumen)

    with (EVIDENCIA / "comparacion_modelos.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(resumenes[0].keys()))
        w.writeheader()
        w.writerows(resumenes)

    columnas = ["modelo", "pedido_exacto", "estado", "lineas", "total", "fecha_entrega", "motivos_revision",
                "pendientes", "sustituciones", "mensaje_coherente", "latencia_p50_s", "latencia_p95_s",
                "costo_por_pedido_usd", "errores"]
    md = [f"# Comparación de modelos ({len(casos)} casos, {datetime.now():%Y-%m-%d %H:%M})", "",
          "| " + " | ".join(columnas) + " |", "|" + "---|" * len(columnas)]
    for r in resumenes:
        md.append("| " + " | ".join(str(r[c]) for c in columnas) + " |")
    (EVIDENCIA / "comparacion_modelos.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nResultados en {EVIDENCIA}")


if __name__ == "__main__":
    main()
