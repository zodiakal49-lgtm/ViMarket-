"""Entorno de pruebas: modo demo activo (códigos de teléfono visibles, datos
de ejemplo, saldo de bienvenida) sin tocar las variables del desarrollador.
Se ejecuta antes de cualquier import de la aplicación."""
import os

os.environ.setdefault("VIMARKET_DEMO", "1")
os.environ.setdefault("VIMARKET_WELCOME_BALANCE", "50000")
os.environ.setdefault("VIMARKET_TOKEN_HOURS", "720")
os.environ.pop("VIMARKET_ADMIN_EMAIL", None)
os.environ.pop("VIMARKET_ADMIN_PASSWORD", None)
