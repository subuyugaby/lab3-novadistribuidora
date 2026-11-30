# Comparación de modelos (106 casos, 2026-11-30 03:48)

| modelo | pedido_exacto | estado | lineas | total | fecha_entrega | motivos_revision | pendientes | sustituciones | mensaje_coherente | latencia_p50_s | latencia_p95_s | costo_por_pedido_usd | errores |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| openai/gpt-4.1-mini | 0.9434 | 0.9623 | 0.9623 | 0.9623 | 0.9906 | 0.9434 | 0.9434 | 1.0 | 1.0 | 2.29 | 3.829 | 0.000651 | 0 |
| google/gemini-2.5-flash-lite | 0.8679 | 0.9057 | 0.8774 | 0.8774 | 1.0 | 0.8868 | 0.8868 | 0.9906 | 1.0 | 1.768 | 3.072 | 0.000101 | 0 |
| anthropic/claude-haiku-5.5 | 0.9906 | 0.9906 | 0.9906 | 0.9906 | 1.0 | 0.9906 | 0.9906 | 1.0 | 1.0 | 1.809 | 2.399 | 0.000581 | 0 |
