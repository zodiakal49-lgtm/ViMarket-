"""Script de arranque de ViMarket: crea la base de datos, carga datos de ejemplo,
programa los trabajos diarios y lanza el servidor (PWA en http://localhost:8000).

Uso: python run.py [--seed-only] [--no-scheduler]
"""
import sys

from app import db


def start_scheduler():
    """Trabajo diario del sistema de oportunidades (documento: 'trabaja
    constantemente y todos los días'): regenera oportunidades, reconstruye el
    índice de búsqueda y refresca el recomendador. APScheduler, gratuito."""
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
    except Exception:
        print("APScheduler no disponible: sin trabajos programados.")
        return None
    from app.core import _ensure_index
    from app.engine import ml

    def daily_cycle():
        try:
            _ensure_index()
            ml._cache.clear()
            from app.commercial import opportunities_cycle
            result = opportunities_cycle()
            print("[scheduler] ciclo diario de oportunidades:", result.get("opportunities_created"), "creadas")
        except Exception as exc:
            print("[scheduler] error en el ciclo diario:", exc)

    sched = BackgroundScheduler(timezone="Africa/Malabo")
    sched.add_job(daily_cycle, "cron", hour=6, minute=0, id="ciclo_diario_oportunidades")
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
            print("Programador diario activo (06:00 Africa/Malabo + refresco horario del índice).")
    import uvicorn
    from app.main import app
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")


if __name__ == "__main__":
    main()
