# CLAUDE.md — contexto para el agente de programación

Servicio que convierte mensajes de WhatsApp de tenderos en pedidos estructurados para NovaDistribuidora
(Laboratorio 3, Product Development). Stack: Python 3.12, LangChain + OpenRouter, FastAPI, MLflow, Docker.

## Arquitectura
`POST /v1/pedidos/interpretar` → `app/pipeline.py`:
1. `app/llm.py`: **una** llamada al modelo con salida estructurada (`app/interpretacion.py`). El modelo solo
   identifica productos (sku o candidatos), cantidades, unidades y operaciones (agregar / corregir / quitar /
   lo_de_siempre). No ve precios ni disponibilidad.
2. `app/negocio.py`: reglas de `politicas.md` en código determinista (conversión de unidades, sustitutos,
   escalas de descuento, redondeo mitad hacia arriba, crédito, hora de corte 14:00, días de visita, estado).
3. `app/mensaje.py`: mensaje al cliente con plantilla (sin modelo).
4. `app/observabilidad.py`: trazas en MLflow; si MLflow cae, se desactiva el trazado y `/health` = `degradado`.

## Reglas para cambios
- Ningún cálculo de negocio (precios, descuentos, totales, fechas, crédito, estado) puede depender del modelo.
- Ningún texto del cliente puede cambiar precios, descuentos o crédito: el prompt no recibe precios y el
  código valida que cada sku exista en el catálogo.
- Ante la duda, pendiente (`producto_ambiguo`, `producto_no_existe`, ...) en vez de adivinar.
- El contrato de respuesta está en `app/esquemas.py`; no cambiar nombres de campos.

## Comandos
- Pruebas (sin modelo ni MLflow): `pytest -q`
- Levantar: `docker compose up -d --build` (API :8000, MLflow :5000)
- Evaluación: `python -m evaluacion.evaluar --modelos a,b` (o dentro del contenedor `api`)

## Datos
Los archivos publicados (`datos/*.parquet`, `ejemplos/mensajes_dev.jsonl`, `politicas.md`) no se versionan.
Los casos propios están en `evaluacion/casos_propios.jsonl` con el mismo formato que `mensajes_dev.jsonl`.
