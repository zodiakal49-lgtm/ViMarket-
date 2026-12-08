"""Script de arranque de ViMarket: crea la base de datos, carga datos de ejemplo,
programa los trabajos en segundo plano y lanza el servidor (PWA en
http://localhost:8000 por defecto; VIMARKET_HOST/VIMARKET_PORT en producción).

Uso: python run.py [--seed-only] [--no-scheduler]
"""
import os
import sys
from datetime import datetime, timezone

from app import db


from app.jobs import (run_job as _run_job, expiry_cycle, orphan_cleanup_cycle,
                      reminder_cycle, relation_engine_cycle, reembed_cycle,
                      automation_cycle_entry)


def start_scheduler():
    """Motor de relaciones trabajando sin parar (documento Objetivo 3: 'trabaja
    constantemente y todos los días... no para hasta que el comprador tenga su
    producto y el vendedor su cliente'):

    - Ciclo de oportunidades cada 10 minutos: relaciona necesidades activas con
      publicaciones compatibles, detecta demanda no cubierta, recomienda con ML
      y notifica a los usuarios con consentimiento. También al publicar, al
      instante (create_listing), sin esperar al ciclo.
    - Ciclo diario a las 06:00 (Africa/Malabo): reconstrucción completa del
      índice, refresco del recomendador y ciclo de oportunidades extendido.
    - Refresco horario del índice de búsqueda.
    """
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except Exception:
        print("APScheduler no disponible: sin trabajos programados.")
        return None
    from app.core import _ensure_index
    from app.engine import ml
    from app.jobs import distribution_cycle, index_refresh_cycle

    def daily_cycle():
        _ensure_index()
        ml._cache.clear()
        relation_engine_cycle()

    sched = BackgroundScheduler(timezone="Africa/Malabo")
    sched.add_job(lambda: _run_job("ciclo_diario_oportunidades", daily_cycle),
                  "cron", hour=6, minute=0, id="ciclo_diario_oportunidades")
    sched.add_job(lambda: _run_job("motor_relaciones_continuo", relation_engine_cycle),
                  "interval", minutes=10,
                  id="motor_relaciones_continuo", max_instances=1, coalesce=True)
    sched.add_job(lambda: _run_job("recordatorios_caducidad", reminder_cycle),
                  "cron", hour=7, minute=0, id="recordatorios_caducidad")
    sched.add_job(lambda: _run_job("refresco_indice", index_refresh_cycle),
                  "interval", hours=1, id="refresco_indice")
    sched.add_job(lambda: _run_job("distribucion_oportunidades", distribution_cycle),
                  "cron", minute=0, id="distribucion_oportunidades")
    sched.add_job(lambda: _run_job("expiracion_publicaciones", expiry_cycle),
                  "cron", hour=5, minute=0, id="expiracion_publicaciones")
    sched.add_job(lambda: _run_job("reembed_publicaciones", reembed_cycle),
                  "cron", hour=5, minute=30, id="reembed_publicaciones")
    sched.add_job(lambda: _run_job("limpieza_huerfanos", orphan_cleanup_cycle),
                  "cron", hour=4, minute=30, id="limpieza_huerfanos")
    sched.add_job(lambda: _run_job("automatizaciones", automation_cycle_entry),
                  "interval", minutes=5, id="automatizaciones",
                  max_instances=1, coalesce=True)
    sched.start()
    return sched


def _bootstrap_admin():
    """Producción: garantiza solo el administrador (nunca datos de ejemplo)."""
    from app.seed import _ensure_admin
    _ensure_admin()


def main():
    db.init_db()
    from app.seed import seed
    from app.engine import catalog
    if "--seed" in sys.argv:
        if not catalog.DEMO_MODE:
            print("--seed ignorado: los datos de demostración solo se crean con VIMARKET_DEMO=1.")
        else:
            result = seed()
            print("Base de datos lista:", result)
    elif catalog.DEMO_MODE:
        result = seed()
        print("Base de datos lista (modo demo):", result)
    else:
        _bootstrap_admin()
        print("Base de datos lista (producción): sin datos de demostración. "
              "Usa --seed con VIMARKET_DEMO=1 si quieres datos de ejemplo.")
    if "--seed-only" in sys.argv:
        return
    if "--no-scheduler" not in sys.argv:
        sched = start_scheduler()
        if sched:
            print("Motor de relaciones continuo activo (ciclo cada 10 min + ciclo diario 06:00 "
                  "Africa/Malabo + refresco horario del índice).")
    import uvicorn
    from app.main import app
    host = os.environ.get("VIMARKET_HOST", "127.0.0.1")
    port = int(os.environ.get("VIMARKET_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
