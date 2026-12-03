"""Para hostings con Phusion Passenger (cPanel «Setup Python App»): el archivo de inicio es este
y el punto de entrada se llama «application»."""
from wsgi import application  # noqa: F401
