from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from datetime import datetime, timezone, timedelta
from extensions import db
from models import Order
from .jobs import order_jobs

scheduler = BackgroundScheduler(timezone="Asia/Shanghai")


def init_scheduler(app):
    if scheduler.running:
        return
    app.app_context().push()
    scheduler.add_job(
        order_jobs.auto_process,
        IntervalTrigger(minutes=1, timezone="Asia/Shanghai"),
        id="order_timout_jobs",
        replace_existing=True,
        kwargs={"app": app},
    )
    scheduler.start()
    return scheduler