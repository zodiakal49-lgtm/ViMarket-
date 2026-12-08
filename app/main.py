"""Punto de entrada de ViMarket. Ejecutar: uvicorn app.main:app --reload"""
from .core import app  # noqa: F401
from . import commercial  # noqa: F401  (registra el resto de rutas)
from . import automations  # noqa: F401  (publicaciones y sustituciones automáticas)
