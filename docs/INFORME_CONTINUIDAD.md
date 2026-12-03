# Informe de continuidad · Plataforma Madurez + asistente Savia

Fecha de corte: noviembre de 2026. Proyecto: plataforma web del semillero (UNIMINUTO Cali) para analizar madurez y calidad de aromáticas (lavanda primero, limoncillo después). Python 3.12 · Flask · YOLO (Ultralytics).

## 1. Estado en una mirada

| Elemento | Estado |
|---|---|
| Plataforma (diseño «Bio-escáner» aprobado, versión `rediseño 3`) | Funciona; sin cambios de diseño en esta entrega |
| **Chatbot Savia (nuevo)** | **Hecho y probado**: botón flotante, ventana, 43 temas, datos de la cuenta, administración |
| Pruebas automáticas | **37 pruebas, todas superadas** (19 de la plataforma + 18 del asistente) |
| Recorrido en navegador (Chromium, escritorio y celular) | Hecho: abrir, preguntar, botones, sin errores propios en consola |
| Modelo YOLO entrenado | **No existe todavía** (modo prototipo por color) |
| Pruebas en iPhone/Android reales, HTTPS, hosting | **No hechas** |
| Recuperar contraseña, PDF, compartir por correo, panel de gráficos | Pendientes |

## 2. Qué es Savia y cómo funciona (verdad técnica)
- **No es IA generativa.** Es un asistente guiado: normaliza la pregunta (sin tildes, raíces de palabras, corrige errores leves), la compara con `data/asistente.json` y devuelve la respuesta documentada. Si no encuentra algo confiable **lo dice** y deja la pregunta anotada (no inventa).
- **Conoce tu cuenta**: «¿cuántas muestras tengo?», «mi última muestra», «categorías de lavanda» (leídas de la base de datos), «¿ya está entrenado el modelo?».
- **Sensible al rol**: temas de administrador (conectar `best.pt`, hosting, usuarios, preguntas pendientes) no se muestran a investigadores.
- **Sensible a la pantalla**: sugiere preguntas distintas en Analizar, Resultado, Registros, etc.
- **Honestidad científica**: cada respuesta lleva una insignia (*criterio propuesto en validación*, *con respaldo en la literatura*, *datos de tu plataforma*) y su fuente.
- **Privacidad**: solo se guarda el texto de preguntas **no respondidas** o marcadas 👎; no se guardan conversaciones. El administrador las ve con «¿Hay preguntas sin respuesta?» o en `GET /api/chat/pendientes`.
- Límite: 20 mensajes por minuto por usuario; 400 caracteres por mensaje.
- No necesita internet ni servicios externos: funciona igual en un hosting.

## 3. Archivos nuevos y modificados
| Archivo | Qué hace |
|---|---|
| `data/asistente.json` | **Base de conocimiento** (43 entradas, conversación, sugerencias por pantalla). Aquí se agregan respuestas |
| `app/chat/motor.py` | Motor de comprensión (sin dependencias externas) |
| `app/chat/rutas.py` | API `/api/chat`: responder, `/inicio`, `/feedback`, `/pendientes` (admin) y respuestas con datos de la cuenta |
| `static/js/chat.js`, `static/css/chat.css` | Botón flotante, ventana, avatar, escritura animada, botones de acción, 👍/👎 |
| `app/schema.sql` | + tabla `chat_log` (se crea sola al iniciar) |
| `app/__init__.py` | Registra el asistente |
| `static/js/app.js` | 2 líneas: expone el estado y avisa cada cambio de pantalla |
| `static/index.html`, `static/sw.js` | Cargan el asistente; caché `madurez-v5` |
| `tests/test_chat.py` | 18 pruebas del asistente |

## 4. Cómo probarlo
```
python -m venv .venv  →  activar  →  pip install -r requirements.txt  →  python run.py
```
Entre, abra cualquier pantalla (el botón circular verde aparece abajo a la derecha). Pruebe: «¿cómo tomo una buena foto?», «¿cuántas muestras tengo?», «categorías de lavanda», «receta de pizza» (debe decir que no sabe). Pruebas: `python -m unittest -v`.

## 5. Calidad medida (con sus límites)
- 69 preguntas de uso real (con y sin tildes y errores): **69 respondidas correctamente** (100 %).
- 12 preguntas fuera de tema: **ninguna respondida con seguridad** (el asistente no inventa).
- **Advertencia**: ese conjunto de prueba lo escribí yo y lo usé para ajustar el asistente; el 100 % es optimista. La prueba de verdad es que 3 o 4 compañeros del semillero le hagan preguntas y revisar las que quedan en «preguntas sin respuesta».

## 6. ¿Y la API de Gemini? Recomendación
**Mi recomendación: no reemplazar lo actual; agregar Gemini como segunda capa opcional (híbrido).**

| | Asistente actual (reglas) | Con Gemini (generativo) |
|---|---|---|
| Responde preguntas fuera de la base | No (lo admite) | Sí, pero puede **inventar** |
| Riesgo para el rigor científico del profesor | Ninguno: solo texto documentado | Hay que limitarlo con instrucciones y la base de conocimiento |
| Costo / internet | Ninguno | Requiere internet y una clave; **verifique límites, costos y condiciones vigentes** en la documentación de Google AI |
| Privacidad | Todo en su servidor | Las preguntas viajan a Google |
| Hosting | Cualquiera | Cualquiera con salida a internet |

**Cómo hacerlo bien (1 día de trabajo):**
1. Crear una cuenta/clave en Google AI Studio y guardarla **solo en el servidor** como variable de entorno (`GEMINI_API_KEY`); **nunca en el JavaScript** ni en el zip.
2. En `app/chat/rutas.py`, cuando el motor devuelva «sin respuesta» o «sugerencias», llamar a una función `consultar_gemini(mensaje, entradas_relacionadas)` (nuevo archivo `app/chat/gemini.py`).
3. Enviar a Gemini: las 3 entradas más cercanas de la base + una instrucción de sistema estricta: *«Responde solo con este contexto; si no alcanza, di que no lo sabes; no inventes datos científicos ni resultados del modelo»*.
4. Marcar esas respuestas con la insignia «Respuesta generada por IA — verificar» y guardarlas para revisión del administrador.
5. Mantener un límite de uso y el interruptor `MADUREZ_GEMINI=0/1`.
6. Probar con preguntas trampa (resultados inventados, plantas fuera del proyecto).
Antes de implementar, confirme con el docente: él exige fuentes verificables, y una IA generativa debe quedar claramente rotulada.

## 7. Pendientes priorizados
1. **Probar el asistente con usuarios reales** y completar `asistente.json` con sus preguntas (0,5 día).
2. Prueba piloto de captura (30 fotos) y armado del conjunto de imágenes (objetivo 1).
3. Entrenar el modelo YOLO de práctica y conectar `best.pt` (el asistente ya explica cómo).
4. Probar en iPhone/Android con HTTPS (cámara en vivo, GPS, instalación).
5. Recuperar/cambiar contraseña, PDF y compartir por correo.
6. Migración a MySQL y publicación (ver `DESPLIEGUE.md`; hosting con soporte Python o VPS).
7. Opcional: capa Gemini (sección 6).

## 8. Para retomar en una conversación nueva (ahorra memoria)
Suba **solo** estos archivos y pegue el texto de abajo:
- `madurez-app-chatbot.zip` (esta entrega) y este informe.

> «Continúa el proyecto Madurez (Flask, Python 3.12, YOLO). Adjunto el zip con el asistente Savia ya implementado y el informe de continuidad. Quiero [elegir: agregar capa Gemini / mejorar la base de conocimiento / preparar el despliegue / otra tarea]. No rehagas lo que ya está: lee primero el README y `docs/INFORME_CONTINUIDAD.md`.»

## 9. Problemas conocidos
- En mi entorno de prueba aparece un error de carga de **Google Fonts** (sin internet); en su computador con internet no ocurre.
- La interfaz queda guardada en el navegador (service worker): si el servidor está apagado la pantalla aún se ve.
- El adaptador de YOLO está probado con un modelo simulado, no con uno real.
