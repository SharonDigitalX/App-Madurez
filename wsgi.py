"""Punto de entrada para producción (gunicorn, uWSGI o Passenger).
Ejemplo VPS:  gunicorn -w 2 -b 127.0.0.1:8000 wsgi:application"""
from app import create_app

application = create_app()
app = application
