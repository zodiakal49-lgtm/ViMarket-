"""Script de arranque de ViMarket: crea la base de datos, carga datos de ejemplo,
programa los trabajos en segundo plano y lanza el servidor (PWA en
http://localhost:8000 por defecto; VIMARKET_HOST/VIMARKET_PORT en producción).

Uso: python run.py [--seed-only] [--no-scheduler]
"""
import os
import sys

from app import db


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

    def relation_engine_cycle():
        try:
            from app.commercial import opportunities_cycle
            result = opportunities_cycle()
            print("[motor-relaciones] ciclo:", result.get("opportunities_created"),
                  "oportunidades creadas,", result.get("ml_recommendations_sent", 0), "recomendaciones ML")
        except Exception as exc:
            print("[motor-relaciones] error en el ciclo:", exc)

    def daily_cycle():
        try:
            _ensure_index()
            ml._cache.clear()
            relation_engine_cycle()
        except Exception as exc:
            print("[scheduler] error en el ciclo diario:", exc)

    sched = BackgroundScheduler(timezone="Africa/Malabo")
    sched.add_job(daily_cycle, "cron", hour=6, minute=0, id="ciclo_diario_oportunidades")
    sched.add_job(relation_engine_cycle, "interval", minutes=10,
                  id="motor_relaciones_continuo", max_instances=1, coalesce=True)
    sched.add_job(_ensure_index, "interval", hours=1, id="refresco_indice")
    sched.start()
    return sched


def main():
    db.init_db()
    from app.seed import seed
    result = seed()
    print("Base de datos lista:", result)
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
