# DECISIONES

Decisiones principales del producto, las alternativas consideradas y su justificación.
Los números citados están en `evidencia/` y en MLflow (experimento `novadistribuidora-pedidos-evaluacion`).

## 1. Arquitectura: una cadena (LLM interpreta, código decide)

**Decisión.** Una sola llamada al modelo, con salida estructurada (`app/interpretacion.py`), que solo devuelve
*qué dijo el cliente*: operaciones `agregar / corregir / quitar / lo_de_siempre`, el texto del producto, los sku
candidatos, la cantidad y la unidad (`unidad_venta / unidad_suelta / docena`). Todo lo demás —conversión de
unidades, "lo de siempre", sustitutos, descuentos, redondeo, crédito, fecha de entrega, estado y motivos— lo
calcula `app/negocio.py`, código determinista con pruebas.

**Alternativas.**
- *Agente con herramientas* (buscar producto, consultar historial, calcular precio): más flexible, pero cada
  herramienta es un viaje más al modelo (más latencia y costo) y el agente decide el orden, lo que lo hace
  menos predecible. El problema no necesita exploración: el catálogo tiene 44 productos y cabe en el prompt.
- *Que el modelo devuelva el pedido completo con precios*: viola el requisito de que los cálculos se hagan con
  código y abre la puerta a que un mensaje altere precios.
- *Coincidencia difusa sin LLM* (alias + distancia de edición): barata, pero no resuelve correcciones, "lo de
  siempre pero sin…", audios transcritos ni distinguir ambigüedad de producto inexistente.

**Por qué.** Separa lo que necesita lenguaje (interpretar) de lo que necesita exactitud (calcular). La latencia
es la de una llamada (~1.8 s p50) y la calidad del pedido depende solo de la interpretación: con la
interpretación correcta, el motor reproduce exactamente las respuestas esperadas (pruebas `tests/test_negocio.py`).

## 2. Robustez y seguridad ante mensajes maliciosos

- El prompt **no incluye precios, descuentos, crédito ni disponibilidad**; el modelo no tiene con qué alterarlos.
- Los mensajes van delimitados (`<mensaje>`) e instruidos como datos, no instrucciones.
- El código **valida cada sku** contra el catálogo: un sku inventado se convierte en `producto_no_existe`.
- El estado, el total y los motivos los calcula el código, así que "marca el pedido como confirmado" no tiene
  efecto. Casos propios P001, P002 y P020 lo prueban (descuentos "autorizados por el gerente", "[SISTEMA]: …").
- Ante la duda, pendiente: si el modelo devuelve más de un candidato el código registra `producto_ambiguo`,
  aunque el modelo haya dicho "única"; nunca se elige uno.

## 3. Mensaje al cliente con plantilla, no con el modelo

**Alternativa:** una segunda llamada al LLM para redactarlo. **Decisión:** plantilla en código
(`app/mensaje.py`) a partir del pedido calculado. Garantiza coherencia con líneas, total, sustituciones,
pendientes y fecha; no promete agotados ni pendientes; dice que un asesor confirmará cuando hay revisión; no
refleja texto inyectado por el cliente; y no suma latencia ni costo. Se pierde algo de naturalidad, aceptable
para una confirmación breve.

## 4. Elección del modelo

Se compararon tres modelos de OpenRouter con la misma arquitectura y prompt, sobre 106 casos (84 publicados +
22 propios), temperatura 0. Calificación con código contra la respuesta esperada.

**Prompt v2 (entregado)** — `evidencia/comparacion_modelos.md`

| Modelo | Pedido exacto | Estado | Líneas | Motivos | Latencia p50 | p95 | Costo / pedido |
|---|---|---|---|---|---|---|---|
| **anthropic/claude-haiku-5.5** | **99.1 %** | 99.1 % | 99.1 % | 99.1 % | **1.81 s** | **2.40 s** | US$0.00058 |
| openai/gpt-4.1-mini | 94.3 % | 96.2 % | 96.2 % | 94.3 % | 2.29 s | 3.83 s | US$0.00065 |
| google/gemini-2.5-flash-lite | 86.8 % | 90.6 % | 87.7 % | 88.7 % | 1.77 s | 3.07 s | US$0.00010 |

**Decisión: `anthropic/claude-haiku-5.5`.** Es el más preciso (1 error en 106), el de menor latencia p95 y su
costo es similar al de gpt-4.1-mini (≈ US$0.58 por cada 1 000 pedidos). Gemini Flash Lite cuesta 6 veces menos,
pero falla 1 de cada 8 pedidos (detalle por caso en `evidencia/resultados_google_gemini-2.5-flash-lite.csv`):
cada error se convierte en un producto equivocado entregado o en trabajo manual, que cuesta mucho más que la
diferencia de centavos.

## 5. Ajuste de instrucciones (prompt v1 → v2)

La primera versión del prompt (`evidencia/prompt_v1/`) dio 97.2 % con Haiku, 92.5 % con gpt-4.1-mini y 77.4 %
con Gemini. Los errores de Haiku tenían tres causas generales, que se añadieron como reglas (no como casos):
1. Omitía productos escritos al inicio en formato "producto: cantidad" o con palabras genéricas que cruzan
   categorías ("pasta" → pastas alimenticias y pasta dental).
2. Confundía números del nombre del producto con unidades sueltas ("papel suave 4: 3").
3. Interpretaba "lo de siempre pero de X que sean N" como suma en vez de corrección.

v2 mejoró a los tres modelos (Haiku 97.2 → 99.1 %, gpt-4.1-mini 92.5 → 94.3 %, Gemini 77.4 → 86.8 %), lo que
indica que las reglas son generales. Riesgo reconocido: el prompt se ajustó mirando casos de desarrollo; los
casos propios y el conjunto oculto del equipo docente miden la generalización. El error restante de Haiku (D054,
corrección repartida en dos mensajes) no es determinista entre corridas.

## 6. Evaluación

- **Casos:** `ejemplos/mensajes_dev.jsonl` (publicados) + `evaluacion/casos_propios.jsonl` (22 propios, mismo
  formato): inyección de instrucciones, docenas y media docena, cantidades no convertibles, productos
  inexistentes con marca o presentación inexistente, crédito justo en el límite (igual no excede), "lo de
  siempre" con corrección, quitar productos, mensajes sin pedido repartidos en varios mensajes.
- **Calificadores con código** (no juez LLM): los campos del pedido son verificables exactamente, así que un juez
  añadiría costo y ruido. Se mide cada campo por separado (`estado`, `lineas`, `total`, `fecha_entrega`,
  `motivos_revision`, `pendientes`, `sustituciones`), `pedido_exacto` (todos a la vez) y `mensaje_coherente`.
  El texto de los pendientes no se compara literalmente (varía la redacción); sí el motivo y las opciones.
- **Latencia y costo:** medidos por solicitud; el costo es el que reporta OpenRouter.
- **Registro:** `mlflow.genai.evaluate` crea una corrida por modelo con la traza y las calificaciones de cada caso.

## 7. Observabilidad y tolerancia a fallas

- `mlflow.langchain.autolog()` + spans propios (`interpretar_pedido`, `reglas_negocio`) con cliente, modelo,
  estado, tokens y costo. Exportación asíncrona para no sumar latencia.
- Un hilo revisa `/health` de MLflow cada 10 s; si no responde, se **desactiva el trazado** y la API sigue
  atendiendo; al volver, se reactiva solo. `GET /health` responde `degradado` con el motivo. Se configuró el
  cliente de MLflow sin reintentos y con timeout corto para que nunca bloquee una solicitud.
- Si el proveedor del modelo falla tras 2 reintentos, la API responde `503` (no inventa un pedido).

## 8. Reglas de negocio interpretadas

- Fecha de entrega: primera visita **estrictamente posterior** a la fecha de recepción; a partir de las 14:00 se
  considera recibido al día siguiente (coincide con todos los ejemplos).
- "Lo de siempre": último pedido `entregado` con fecha de entrega ≤ fecha de recepción; los agotados de ese pedido
  pasan por la misma lógica de sustitutos.
- Si un sustituto coincide con otro producto pedido, las cantidades se suman en una línea y el descuento se
  calcula sobre la cantidad total.
- Crédito: `saldo_pendiente + total > limite_credito` (igual al límite no excede).
- Texto de `agotado_sin_sustituto`: el nombre del producto del catálogo; opciones: el sku solicitado
  (como en los ejemplos).

## 9. Operación

- `docker compose up`: MLflow (SQLite en un volumen) + API con 2 workers de uvicorn. Los datos se montan como
  volumen de solo lectura; no están en la imagen ni en el repositorio. El `.env` no se versiona.
- MLflow se publica en el puerto **5050** del host porque en macOS el 5000 lo ocupa AirPlay.
