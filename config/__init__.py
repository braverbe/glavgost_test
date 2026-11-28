"""Конфигурация проекта. Импорт Celery-приложения гарантирует, что @shared_task
привязываются к нему при старте Django."""

from config.celery import app as celery_app

__all__ = ("celery_app",)
