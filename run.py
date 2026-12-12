"""Script de arranque de ViMarket: crea la base de datos, carga datos de ejemplo,
programa los trabajos en segundo plano y lanza el servidor (PWA en
http://localhost:8000 por defecto; VIMARKET_HOST/VIMARKET_PORT en producci\u00f3n).

Uso: python run.py [--seed-only] [--no-scheduler]
"""
import os
import sys
from datetime import datetime, timezone

from app import db


from app.jobs import (run_job as _run_job, expiry_cycle, orphan_cleanup_cycle,
                      reminder_cycle, relation_engine_cycle, reembed_cycle,
                      automation_cycle_entry, events_cycle, demand_cycle,
                      risk_cycle, distribution_cycle, index_refresh_cycle)


def scheduled_jobs():
    """Definici\u00f3n declarativa de TODOS los trabajos programados (PROMPT 2 \u00a73).

    Una \u00daNICA infraestructura de trabajos (APScheduler en el proceso de la API;
    el worker pg-boss de services/jobs-worker llama a los mismos ciclos v\u00eda
    /api/internal/jobs/*). Cada entrada: (id, funcion, disparador, kwargs).
    - max_instances=1 + coalesce: protecci\u00f3n contra ejecuciones simult\u00e1neas
      del mismo trabajo (los consumidores adem\u00e1s son idempotentes).
    - ciclo_eventos cada 60 s: baja latencia + recuperaci\u00f3n de dead-letter.
    - ciclo_demanda cada 15 min: reevaluaci\u00f3n continua de necesidades vivas,
      caducidad y avisos de demanda cubierta (adem\u00e1s reacciona al publicar).
    - ciclo_riesgos cada hora: detectores preventivos; NUNCA sanciona solo.
    """
    return [
        ("ciclo_eventos", events_cycle, "interval",
         {"seconds": 60, "max_instances": 1, "coalesce": True}),
        ("ciclo_demanda", demand_cycle, "interval",
         {"minutes": 15, "max_instances": 1, "coalesce": True}),
        ("ciclo_riesgos", risk_cycle, "cron",
         {"minute": 20, "max_instances": 1, "coalesce": True}),
        ("ciclo_diario_oportunidades", None, "cron", {"hour": 6, "minute": 0}),
        ("motor_relaciones_continuo", relation_engine_cycle, "interval",
         {"minutes": 10, "max_instances": 1, "coalesce": True}),
        ("recordatorios_caducidad", reminder_cycle, "cron",
         {"hour": 7, "minute": 0}),
        ("refresco_indice", index_refresh_cycle, "interval", {"hours": 1}),
        ("distribucion_oportunidades", distribution_cycle, "cron",
         {"minute": 0}),
        ("expiracion_publicaciones", expiry_cycle, "cron",
         {"hour": 5, "minute": 0}),
        ("reembed_publicaciones", reembed_cycle, "cron",
         {"hour": 5, "minute": 30}),
        ("limpieza_huerfanos", orphan_cleanup_cycle, "cron",
         {"hour": 4, "minute": 30}),
        ("automatizaciones", automation_cycle_entry, "interval",
         {"minutes": 5, "max_instances": 1, "coalesce": True}),
    ]


def start_scheduler():
    """Motor de relaciones trabajando sin parar (documento Objetivo 3: 'trabaja
    constantemente y todos los d\u00edas... no para hasta que el comprador tenga su
    producto y el vendedor su cliente')."""
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except Exception:
        print("APScheduler no disponible: sin trabajos programados.")
        return None

    from app.core import _ensure_index
    from app.engine import ml

    def daily_cycle():
        _ensure_index()
        ml._cache.clear()
        relation_engine_cycle()

    especiales = {"ciclo_diario_oportunidades": daily_cycle}
    sched = BackgroundScheduler(timezone="Africa/Malabo")
    for job_id, fn, trigger, kwargs in scheduled_jobs():
        fn_real = especiales.get(job_id, fn)
        sched.add_job(lambda f=fn_real, jid=job_id: _run_job(jid, f),
                      trigger, id=job_id, **kwargs)
    sched.start()
    return sched


def _bootstrap_admin():
    """Producci\u00f3n: garantiza solo el administrador (nunca datos de ejemplo)."""
    from app.seed import _ensure_admin
    _ensure_admin()


def main():
    db.init_db()
    from app.seed import seed
    from app.engine import catalog
    if "--seed" in sys.argv:
        if not catalog.DEMO_MODE:
            print("--seed ignorado: los datos de demostraci\u00f3n solo se crean con VIMARKET_DEMO=1.")
        else:
            result = seed()
            print("Base de datos lista:", result)
    elif catalog.DEMO_MODE:
        result = seed()
        print("Base de datos lista (modo demo):", result)
    else:
        _bootstrap_admin()
        print("Base de datos lista (producci\u00f3n): sin datos de demostraci\u00f3n. "
              "Usa --seed con VIMARKET_DEMO=1 si quieres datos de ejemplo.")
    if "--seed-only" in sys.argv:
        return
    if "--no-scheduler" not in sys.argv:
        sched = start_scheduler()
        if sched:
            print("Motores continuos activos: eventos (60 s), demanda (15 min), "
                  "riesgos (hora en punto :20), relaciones (10 min) y ciclo diario 06:00 Africa/Malabo.")
    import uvicorn
    from app.main import app
    host = os.environ.get("VIMARKET_HOST", "127.0.0.1")
    port = int(os.environ.get("VIMARKET_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
