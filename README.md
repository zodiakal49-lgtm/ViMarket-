# ViMarket

Marketplace multivendedor de intermediación inteligente de Guinea Ecuatorial.
Implementación 100% funcional del plan de empresa: búsqueda inteligente
trilingüe (ES/FR/EN), matching bidireccional con condiciones obligatorias y
generación y distribución automática de oportunidades comerciales.

## Ejecutar

```bash
pip install -r requirements.txt
python3 setup_dictionaries.py   # primera vez: descarga los 3 diccionarios trilingües
python3 run.py                  # http://127.0.0.1:8000
```

Cuentas demo: `vendedor@vimarket.gq` / `comprador2@vimarket.gq` … contraseña `demo1234`.

## Estructura

- `app/core.py` — API: auth, publicaciones, búsqueda coordinada (RRF), IA con cuotas, necesidades, llamadas, subida de fotos
- `app/commercial.py` — chat, tiendas, ciclo de oportunidades, monetización, leads, inteligencia de mercado, PWA
- `app/engine/` — motores: nlp, search_index (Whoosh), semantic (512d + RRF), matching (Haversine, bandas de precio), opportunities, analytics, intelligence, ml, monetization, plans, thesaurus (3 diccionarios)
- `static/` — PWA vanilla
- `tests/` — 42 tests (pytest)

100% gratuito y local: sin servicios de pago ni pasarela (saldo interno demo).
