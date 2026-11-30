# NovaDistribuidora · Toma de pedidos por WhatsApp

Servicio con modelos de lenguaje que convierte los mensajes informales de los tenderos en pedidos
estructurados y verificables: líneas con precio, descuento y subtotal, total, fecha de entrega,
sustituciones, pendientes y motivos de revisión, más un mensaje de confirmación para el cliente.

**Stack:** LangChain + OpenRouter · FastAPI · MLflow · Docker Compose. Ver [DECISIONES.md](DECISIONES.md).

## Estructura

```
app/
  main.py            API FastAPI (contrato del Anexo)
  esquemas.py        validación de solicitudes y respuestas
  pipeline.py        orquestación: modelo -> reglas -> mensaje
  llm.py             cadena LangChain (prompt + salida estructurada vía OpenRouter)
  interpretacion.py  esquema de lo que devuelve el modelo
  negocio.py         reglas de politicas.md en código (precios, descuentos, fechas, crédito, estado)
  mensaje.py         mensaje al cliente (plantilla)
  observabilidad.py  trazas en MLflow y tolerancia a su caída
  datos.py, config.py
tests/               pruebas automatizadas (no usan el modelo)
evaluacion/
  evaluar.py         evaluación y comparación de modelos en MLflow
  casos_propios.jsonl casos propios (mismo formato que mensajes_dev.jsonl)
evidencia/           resultados de la comparación y capturas de MLflow
```

## 1. Colocar los datos publicados

Los datos no forman parte del repositorio. Descomprima el archivo publicado en el GES **en la raíz del
repositorio**, de modo que quede así:

```
datos/productos.parquet
datos/sinonimos.parquet
datos/precios_escala.parquet
datos/clientes.parquet
datos/historial_pedidos.parquet
ejemplos/mensajes_dev.jsonl
politicas.md
catalogo_problemas.md
```

La API solo necesita `datos/`. `ejemplos/` se usa para la evaluación.

## 2. Configurar credenciales

```bash
cp .env.example .env
```

Edite `.env` y coloque su `OPENROUTER_API_KEY`. El modelo entregado es el de `MODELO` en `.env.example`.

## 3. Levantar el producto

```bash
docker compose up -d --build
```

- API: http://localhost:8000 (documentación interactiva en http://localhost:8000/docs)
- MLflow: http://localhost:5050 (experimento `novadistribuidora-pedidos` con una traza por solicitud)

Ejemplo:

```bash
curl -s -X POST http://localhost:8000/v1/pedidos/interpretar -H "Content-Type: application/json" -d '{"cliente_id":"C001","fecha_hora":"2026-11-23T15:20","mensajes":["Buenas, mándeme 2 fardos de kola 600, una caja de aceite","y 48 latas de energía max"]}'
```

```bash
curl -s http://localhost:8000/health
```

`/health` responde `{"estado":"ok"}` o, si MLflow no está disponible, `{"estado":"degradado","motivo":"..."}`;
en ese caso la API sigue interpretando pedidos y reactiva las trazas sola cuando MLflow vuelve.

Respuestas de error: cliente inexistente → `404`; solicitud inválida (campos faltantes, `mensajes` vacío,
fecha mal formada) → `422` con `detail` explicando el motivo; falla del proveedor del modelo → `503`.

## 4. Pruebas automatizadas

No llaman al modelo ni requieren MLflow (usan un intérprete falso). Necesitan la carpeta `datos/`.

```bash
docker compose exec api pytest -q
```

O localmente:

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pytest -q
```

## 5. Reproducir la evaluación

Corre los 84 casos publicados más los 22 propios (`evaluacion/casos_propios.jsonl`) con cada modelo de
`MODELOS_EVAL`, los califica con código y registra todo en MLflow (experimento
`novadistribuidora-pedidos-evaluacion`: una corrida por modelo, con trazas y calificaciones por caso).

Con el producto levantado:

```bash
docker compose exec api python -m evaluacion.evaluar
```

Para evaluar otros modelos:

```bash
docker compose exec api python -m evaluacion.evaluar --modelos openai/gpt-4.1-mini,google/gemini-2.5-flash-lite
```

Los resultados quedan en `evidencia/comparacion_modelos.md`, `evidencia/comparacion_modelos.csv` y
`evidencia/resultados_<modelo>.csv` (detalle por caso).

Calificaciones (todas con código, contra la respuesta esperada): `estado`, `lineas`, `total`,
`fecha_entrega`, `motivos_revision`, `pendientes` (motivo + opciones), `sustituciones`, `pedido_exacto`
(todas a la vez) y `mensaje_coherente`. Además: latencia p50/p95 y costo por pedido (reportado por OpenRouter).
