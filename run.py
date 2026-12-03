"""Punto de entrada. Uso:  python run.py   (abre http://127.0.0.1:5000)"""
import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    # host 0.0.0.0 permite abrir la plataforma desde el celular en la misma red Wi-Fi.
    app.run(host=os.environ.get("MADUREZ_HOST", "127.0.0.1"),
            port=int(os.environ.get("MADUREZ_PORT", "5000")), debug=True)
