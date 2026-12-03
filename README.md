# Madurez · plataforma web de análisis de imágenes (primer avance)

Plataforma web *responsive* (celular, tableta y computador) para analizar imágenes de plantas
aromáticas (lavanda y limoncillo), estimar su etapa de madurez o calidad visual y guardar cada
análisis con su **adquisición** (campo o ciudad; cultivo, vivero, etc.) y su **origen geográfico**
(departamento, municipio, vereda o barrio, coordenadas). Hecha en **Python (Flask)** para que el
reconocimiento con **YOLO** (Ultralytics) corra en el mismo servidor.

> **Estado: primer avance (estructura e interfaz).** Todavía no hay un modelo YOLO entrenado.
> Mientras tanto la plataforma usa un **analizador prototipo por color** con umbrales provisionales,
> y la interfaz lo advierte siempre. No use sus resultados como datos de investigación.

## 1. Cómo ejecutarla (Windows, Mac o Linux)

Requisito: Python 3.10 o superior.

```bash
python -m venv .venv
# Windows:        .venv\Scripts\activate
# Mac / Linux:    source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

Abra http://127.0.0.1:5000. El primer usuario que se registre queda como **administrador** (no existe un administrador de fábrica). Si no puede entrar como administrador, vea `docs/ACCESO_ADMINISTRADOR.md`.

- Datos de demostración (imágenes dibujadas, no plantas reales): `python scripts/seed_demo.py`
  (usuario `demo@uniminuto.edu.co`, contraseña `demo12345`).
- Pruebas automáticas: `python -m unittest -v` (19 pruebas).
- Desde el celular en la misma red Wi‑Fi: `MADUREZ_HOST=0.0.0.0 python run.py` y abrir
  `http://IP-DEL-COMPUTADOR:5000`. **La ubicación (GPS) y el escaneo en vivo exigen HTTPS** (o
  localhost); las pestañas *Cargar* y *Foto* funcionan sin HTTPS.
- Variables útiles: `MADUREZ_SECRET` (obligatoria en producción), `MADUREZ_DB`, `MADUREZ_DOMINIO`
  (por ejemplo `uniminuto.edu.co` para aceptar solo correos institucionales), `MADUREZ_ANALISIS`
  (`auto`, `color` o `yolo`).

## 2. Estructura

```
madurez-app/
├── run.py                  arranque
├── requirements.txt
├── app/
│   ├── __init__.py         crea la aplicación Flask
│   ├── config.py           configuración (umbrales provisionales, límites)
│   ├── schema.sql          tablas de la base de datos
│   ├── db.py               conexión y datos iniciales (proyecto, etapas, categorías)
│   ├── auth.py             registro, inicio de sesión y roles
│   ├── api.py              rutas /api (análisis, registros, exportación, proyecto)
│   └── analisis/
│       ├── base.py         contrato común de los analizadores
│       ├── color.py        analizador PROTOTIPO por color HSV
│       ├── yolo_cls.py     adaptador para YOLO clasificación (YOLO11-cls, YOLO26-cls)
│       └── calidad.py      verificación de tamaño, luz y enfoque de la foto
├── data/                   especies y categorías, adquisición, municipios del Valle del Cauca
├── models/                 aquí se copia el modelo entrenado (best.pt)
├── public/                 interfaz: index.html, css/app.css, js/app.js, manifest, sw.js, íconos
├── tests/test_api.py
└── scripts/seed_demo.py
```

## 3. Cómo funciona un análisis

1. La persona carga una imagen, toma una foto o escanea en vivo, y completa **datos de la muestra,
   adquisición y origen geográfico**.
2. `POST /api/analizar` valida los datos, revisa la calidad de la foto, llama al analizador
   (`app.analizador.analizar(imagen, especie)`), guarda imagen, muestra y análisis (estado *borrador*).
3. La pantalla de **Resultado** muestra categoría, índice visual, indicadores, advertencias y el
   bloque **Adquisición y origen geográfico**. Al pulsar *Guardar en mis registros* la muestra pasa a
   *guardada* y aparece en **Registros** (búsqueda, filtros, exportación CSV, Excel y JSON).
4. Un investigador puede **corregir la etiqueta** del modelo en el detalle de la muestra.

### Parámetros pedidos por el docente
| Parámetro | Dónde se captura | Dónde se muestra |
|---|---|---|
| Procedencia: **Campo** o **Ciudad** | Analizar › Adquisición | Resultado, Detalle, Registros (filtro Origen), exportación |
| Tipo de adquisición (cultivo o finca, vivero, plaza de mercado, huerta o jardín…) | Analizar › Adquisición | ídem |
| Departamento, municipio (lista de los 42 del Valle del Cauca), vereda/corregimiento/barrio | Analizar › Origen geográfico | ídem |
| Coordenadas (botón «Usar mi ubicación») | Analizar › Origen geográfico | ídem (enlace al mapa) |

## 4. Conectar el modelo YOLO cuando esté entrenado

1. Entrene con carpetas `train/val/test`, una subcarpeta por clase (`L1`, `L2`, …).
   Ejemplo: `yolo classify train data=piloto_dataset model=yolo11n-cls.pt epochs=30 imgsz=224`
2. Copie `runs/classify/train/weights/best.pt` a `models/lavanda_cls.pt` (y `models/limoncillo_cls.pt`
   si entrena otro modelo; `models/modelo_cls.pt` sirve para ambos).
3. `pip install ultralytics` y reinicie. Con `MADUREZ_ANALISIS=auto` la plataforma detecta el archivo y
   deja de usar el prototipo; los nombres de clase del modelo deben coincidir con los códigos de las
   categorías del proyecto (`L1`…`L4`, `S1`…`S3`).
4. Para comparar versiones (YOLO11 y YOLO26) entrene dos modelos con el mismo conjunto y cambie el archivo.

> El adaptador (`app/analisis/yolo_cls.py`) está probado con un modelo simulado; **falta probarlo con un
> modelo real entrenado**.

## 5. API (resumen)

| Método y ruta | Qué hace |
|---|---|
| `POST /api/auth/registro`, `/login`, `/logout`; `GET /api/auth/yo` | Acceso y perfil |
| `GET /api/config` | Especies, categorías, procedencias, tipos de adquisición, municipios, estado del modelo |
| `POST /api/analizar` | Imagen + datos → muestra y análisis (borrador) |
| `POST /api/analizar/frame` | Análisis rápido de un fotograma (escaneo en vivo; no guarda) |
| `GET /api/muestras` (filtros `q`, `especie`, `categoria`, `procedencia`, `tipo_adquisicion`, `municipio`, `desde`, `hasta`, `mias`) | Registros |
| `GET/PATCH/DELETE /api/muestras/<id>`; `POST /api/muestras/<id>/guardar` | Detalle, corrección de etiqueta, datos de referencia, borrado |
| `GET /api/export?formato=csv\|xlsx\|json` | Exportación de lo filtrado o seleccionado |
| `GET /api/proyecto`; `POST /api/proyecto/etapas`, `/categorias`, `/campos` (administrador) | Proyecto, etapas, categorías y campos |

## 6. Seguridad y límites de este avance

- Contraseñas con hash (Werkzeug) y sesión en cookie firmada. **Cambie `MADUREZ_SECRET`** y use **HTTPS** al publicar.
- La base de datos es **SQLite** en desarrollo. El anteproyecto prevé MySQL: el esquema (`schema.sql`) es portable,
  pero habrá que adaptar `db.py` (por ejemplo con SQLAlchemy y PyMySQL).
- Pendiente de la siguiente entrega: exportar a PDF, compartir por correo o enlace de solo lectura, panel de gráficos,
  trabajo sin conexión, copia de seguridad y pruebas en dispositivos reales (iPhone y Android).
- Los umbrales de color y los de calidad de foto (`app/config.py`) son provisionales.
- Aviso de licencia: el paquete `ultralytics` usa AGPL-3.0.

## 7. Plan sugerido para 5 días hábiles

| Día | Trabajo | Resultado |
|---|---|---|
| 1 | Instalar, ejecutar, recorrer las pantallas y leer `schema.sql`, `api.py` y `app.js`. Ajustar textos y colores. | Entorno funcionando y entendido |
| 2 | Revisar con el docente categorías, campos y listas (tipos de adquisición, municipios). Ajustar `data/*.json`. | Datos de referencia validados |
| 3 | Probar en celular (iPhone y Android) con HTTPS; corregir lo que falle en la interfaz. | Informe de pruebas de interfaz |
| 4 | Con las fotos del piloto: renombrar, armar carpetas y entrenar el modelo de práctica; copiar `best.pt`. | Plataforma con el modelo de práctica |
| 5 | Pruebas finales, capturas, documento del avance y demostración. | Entrega |

## 8. Identidad visual «Bio-escáner»

Verdes: solo la paleta del semillero (`#E9F2E0`, `#CBE2C1`, `#9AC59A`, `#5F9A78`, `#2F5F4D`), más los acentos crema, naranja
suave y ámbar. Todo está en `public/css/app.css` (variables al inicio) y `public/js/app.js`.

**Fotografías de fondo:** `public/img/plantas/` contiene `lavanda.jpg`, `limoncillo.jpg`, `romero.jpg` y `fondo.jpg`.
Hoy son ilustraciones con profundidad de campo. **Para usar fotos reales basta con reemplazar esos archivos por sus propias
fotos con el mismo nombre** (JPG horizontal de 1400×1000 px o más, menos de 300 KB). Use fotos tomadas por el semillero o con
licencia libre. No hace falta tocar el código.

El fondo del acceso rota lavanda → limoncillo → romero; el romero es solo imagen decorativa (las especies de estudio siguen
siendo lavanda y limoncillo). Las cifras que se muestran en el acceso son ilustrativas, no vienen del modelo.

## 9. YOLO

El adaptador es de **clasificación** (`yolo26n-cls.pt` o `yolo11n-cls.pt`): una carpeta por clase (`L1`…`L4`, `S1`…`S3`).
Con un modelo de detección o segmentación el adaptador avisa con un mensaje claro en lugar de fallar en silencio.

## 10. Despliegue en un hosting con dominio

Ver `DESPLIEGUE.md`.


## Asistente Savia (chatbot de ayuda)
Botón flotante en todas las pantallas (menos el acceso). Responde con la base de conocimiento `data/asistente.json` y con datos de tu cuenta; no es IA generativa y no inventa. Para ampliarlo, agrega una entrada con `id`, `ejemplos` (cómo preguntaría un usuario), `claves`, `texto` y `acciones`, y ejecuta `python -m unittest tests.test_chat`. El administrador ve las preguntas no respondidas con «¿Hay preguntas sin respuesta?». Detalle y pendientes en `docs/INFORME_CONTINUIDAD.md`.
