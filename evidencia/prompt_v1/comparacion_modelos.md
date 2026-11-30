# Comparación de modelos (106 casos, 2026-11-30 03:44)

| modelo | pedido_exacto | estado | lineas | total | fecha_entrega | motivos_revision | pendientes | sustituciones | mensaje_coherente | latencia_p50_s | latencia_p95_s | costo_por_pedido_usd | errores |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| openai/gpt-4.1-mini | 0.9245 | 0.9623 | 0.9717 | 0.9717 | 0.9906 | 0.9434 | 0.934 | 1.0 | 1.0 | 2.284 | 3.374 | 0.000496 | 0 |
| google/gemini-2.5-flash-lite | 0.7736 | 0.8679 | 0.8019 | 0.8019 | 1.0 | 0.8113 | 0.7925 | 0.9811 | 1.0 | 1.756 | 2.286 | 0.00017 | 0 |
| anthropic/claude-haiku-5.5 | 0.9717 | 0.9906 | 0.9811 | 0.9811 | 1.0 | 0.9906 | 0.9811 | 1.0 | 1.0 | 1.83 | 2.724 | 0.000551 | 0 |
