from celery import Celery
from celery.schedules import crontab


celery_app = Celery(
    "stalkre_backend",
    broker="redis://redis:6379/0",
    backend="redis://redis:6379/0"
)

celery_app.conf.task_routes = {
    "app.core.tasks.image_tasks.process_image": {"queue": "images"},
    "app.core.tasks.image_tasks.save_detection_parameters": {"queue": "images"},
    "app.core.tasks.image_tasks.process_common_words": {"queue": "images"},
    "app.core.tasks.image_tasks.test_periodic_task": {"queue": "images"},
}



celery_app.conf.timezone = 'UTC'
celery_app.conf.enable_utc = True

celery_app.conf.beat_schedule = {
    'run-test-task-every-minute': {
        'task': 'app.core.tasks.image_tasks.test_periodic_task',
        'schedule': crontab(minute=0, hour=0),
    },
}


import app.core.tasks.image_tasks