# Despliegue en Vercel (plan gratuito Hobby) — Fase 1

La app corre como una función Python (Flask) de Vercel. Como el disco de Vercel es efímero, los datos viven fuera:
**Neon (Postgres)** para la base y **Vercel Blob** para las fotos. Ambos se conectan desde el panel de Vercel.

## Pasos (≈ 20 minutos)

1. **Subir a GitHub.** Cree un repositorio privado y suba esta carpeta (`.env` ya está en `.gitignore`).
2. **Importar en Vercel.** vercel.com/new → elija el repositorio. Vercel detecta Flask solo (usa `index.py` y
   `requirements.txt`). No cambie comandos de build.
3. **Crear la base.** En el proyecto: *Storage → Create → Neon (Postgres)* y conéctelo al proyecto.
   Esto agrega `DATABASE_URL` automáticamente.
4. **Crear el almacén de fotos.** *Storage → Create → Blob* y conéctelo. Agrega `BLOB_READ_WRITE_TOKEN`.
5. **Variables.** *Settings → Environment Variables*: `MADUREZ_SECRET` = un texto largo y secreto
   (obligatoria). Opcional: `MADUREZ_DOMINIO=uniminuto.edu.co`.
6. **Desplegar** (*Deployments → Redeploy* si ya había uno). Abra la URL: el **primer usuario que se registre es administrador**.

Si falta alguna variable, la app lo dice en el registro de la función con un mensaje claro (no pierde datos en silencio).

## Prueba de humo (haga esto antes de dar el enlace a nadie)

- [ ] Registrarse e iniciar sesión.
- [ ] Analizar una foto de **más de 4 MB** desde el celular (se reduce sola en el navegador).
- [ ] Guardar la muestra y verla en *Registros*; recargar la página y comprobar que sigue ahí.
- [ ] Abrir el detalle y ver la imagen (viene de Blob).
- [ ] Preguntarle algo a Savia varias veces seguidas (el límite de 20 por minuto ahora vive en la base).
- [ ] En Neon (SQL Editor): `SELECT COUNT(*) FROM muestras;` debe coincidir.
- [ ] Borrar la muestra y comprobar que la foto desaparece de Blob.

## Límites a tener presentes

- **Hobby es solo para uso personal no comercial.** Un semillero académico encaja; confírmelo en los términos vigentes de Vercel.
- **Neon (gratis) se duerme** tras unos minutos sin uso: la primera petición puede tardar un par de segundos.
- **Blob en Hobby no admite compra de espacio extra** y se pausa al llegar al tope: por eso las fotos se guardan a máx. 2048 px.
- **Cuerpo de petición ≤ 4,5 MB**: la interfaz reduce las fotos grandes antes de subirlas.
- **YOLO con `ultralytics`/PyTorch no cabe en Vercel.** Entrene fuera (Colab), exporte a ONNX y use `onnxruntime`. Mientras tanto funciona el prototipo por color.
- **Service worker:** tras cada despliegue, si ve una versión vieja: DevTools → Application → Service Workers → Unregister.

## Trabajo local (sin Vercel)

Sin `DATABASE_URL` ni `BLOB_READ_WRITE_TOKEN` la app usa SQLite y disco, igual que antes: `python run.py`.
Pruebas: `python -m unittest -v` (49 pruebas).

## Si ve un error al analizar una imagen

1. Los errores de `/api` ahora llegan como JSON con un campo `tipo_error` (ej. `OperationalError`, `BlobError`).
2. Para ver el mensaje completo agregue en Vercel la variable `MADUREZ_DEBUG=1`, redespliegue, repita la prueba y
   **quítela después** (muestra detalles internos).
3. El traceback completo queda siempre en *Vercel → proyecto → Logs* (filtre por `/api/analizar`).
