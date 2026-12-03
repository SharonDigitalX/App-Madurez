# Despliegue (hosting con dominio)

La plataforma es una aplicación **Flask (Python 3.12)** con base de datos SQLite y la interfaz en `public/`. No usa Node,
Tailwind ni librerías por CDN: solo carga las tipografías de Google Fonts (con alternativa si no cargan).

## Qué tipo de hosting sirve
- Un hosting compartido «solo PHP» **no** ejecuta Flask. Se necesita un plan con soporte Python (por ejemplo «Setup Python App»
  de cPanel con Passenger) o un **VPS**. Confirme con su proveedor, porque depende del plan.
- **YOLO/PyTorch (`ultralytics`) es pesado** (varios GB de disco y memoria). Lo habitual es un VPS. Si el plan no lo soporta,
  la interfaz puede publicarse y el análisis YOLO correr en otro equipo; mientras tanto la app funciona en modo prototipo.

## Pasos en un VPS (Ubuntu)
1. Subir la carpeta del proyecto y crear el entorno: `python3.12 -m venv .venv && . .venv/bin/activate && pip install -r requirements-prod.txt`
2. Variables de entorno obligatorias: `MADUREZ_SECRET` (texto largo y secreto), `MADUREZ_HTTPS=1`, y opcional
   `MADUREZ_DOMINIO=uniminuto.edu.co` para aceptar solo correos institucionales.
3. Guardar datos fuera del código: `MADUREZ_DB=/var/madurez/madurez.db` y `MADUREZ_UPLOADS=/var/madurez/imagenes`.
4. Ejecutar: `gunicorn -w 2 -b 127.0.0.1:8000 wsgi:application` (como servicio systemd) y poner Nginx o Apache con HTTPS por delante.
5. Instalar `ultralytics` cuando exista el modelo y copiar `best.pt` a `models/` (ver `models/LEEME.txt`).

## Con Passenger (cPanel)
Archivo de inicio `passenger_wsgi.py`, punto de entrada `application`, Python 3.12, `pip install -r requirements.txt`, y reiniciar
tras cada cambio (`tmp/restart.txt`).

## Para ver cambios de diseño sin sorpresas
El servidor envía la interfaz sin caché y el service worker usa la red primero. Si se ve una versión vieja: DevTools → Application
→ Service Workers → Unregister, y recargar con Ctrl+F5.
