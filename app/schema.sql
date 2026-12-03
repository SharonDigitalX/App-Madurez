-- Esquema de la base de datos (SQLite en desarrollo; portable a MySQL ajustando tipos)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    correo TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL,
    clave_hash TEXT NOT NULL,
    rol TEXT NOT NULL DEFAULT 'investigador' CHECK (rol IN ('administrador','investigador')),
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS proyectos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    descripcion TEXT,
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS etapas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
    nombre TEXT NOT NULL,
    orden INTEGER NOT NULL DEFAULT 1,
    activa INTEGER NOT NULL DEFAULT 0
);

-- Categorías de madurez o calidad: se definen por proyecto, no en el código.
CREATE TABLE IF NOT EXISTS categorias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
    especie TEXT NOT NULL,              -- lavanda, limoncillo, ...
    codigo TEXT NOT NULL,               -- L1, L2, S1... (coincide con la carpeta de YOLO)
    nombre TEXT NOT NULL,
    descripcion TEXT,
    orden INTEGER NOT NULL DEFAULT 1,
    UNIQUE (proyecto_id, especie, codigo)
);

-- Campos adicionales de la muestra definidos por el proyecto.
CREATE TABLE IF NOT EXISTS campos_proyecto (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proyecto_id INTEGER NOT NULL REFERENCES proyectos(id) ON DELETE CASCADE,
    nombre TEXT NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'Texto'
);

CREATE TABLE IF NOT EXISTS muestras (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL UNIQUE,                         -- ej. M-2026-0014
    proyecto_id INTEGER NOT NULL REFERENCES proyectos(id),
    etapa_id INTEGER REFERENCES etapas(id),
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
    especie TEXT NOT NULL,
    lote TEXT,
    fecha_toma TEXT NOT NULL,
    -- Origen geográfico (parámetro pedido por el docente)
    origen_departamento TEXT NOT NULL,
    origen_municipio TEXT NOT NULL,
    origen_zona TEXT,                                    -- vereda, corregimiento o barrio
    latitud REAL,
    longitud REAL,
    -- Adquisición (parámetro pedido por el docente)
    procedencia TEXT NOT NULL CHECK (procedencia IN ('Campo','Ciudad')),
    tipo_adquisicion TEXT NOT NULL,                      -- cultivo, vivero, mercado...
    nombre_sitio TEXT,                                   -- finca o vivero
    notas TEXT,
    extra TEXT NOT NULL DEFAULT '{}',                    -- campos adicionales y datos de referencia (JSON)
    estado TEXT NOT NULL DEFAULT 'borrador' CHECK (estado IN ('borrador','guardada')),
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS imagenes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    muestra_id INTEGER NOT NULL REFERENCES muestras(id) ON DELETE CASCADE,
    archivo TEXT NOT NULL,
    nombre_original TEXT,
    ancho INTEGER, alto INTEGER, tamano_bytes INTEGER,
    via TEXT NOT NULL DEFAULT 'carga' CHECK (via IN ('carga','foto','escaner')),
    dispositivo TEXT,
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS analisis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    muestra_id INTEGER NOT NULL REFERENCES muestras(id) ON DELETE CASCADE,
    imagen_id INTEGER NOT NULL REFERENCES imagenes(id) ON DELETE CASCADE,
    modelo TEXT NOT NULL,                                -- nombre y versión del modelo
    entrenado INTEGER NOT NULL DEFAULT 0,                -- 0 = modo prototipo
    categoria_modelo TEXT,                               -- código estimado por el modelo
    confianza REAL,                                      -- 0 a 1; NULL si el modelo no la entrega
    indice_visual REAL,                                  -- 0 a 100
    indicadores TEXT NOT NULL DEFAULT '{}',              -- JSON
    advertencias TEXT NOT NULL DEFAULT '[]',             -- JSON (calidad de la foto)
    categoria_investigador TEXT,                         -- corrección humana
    corregido_por INTEGER REFERENCES usuarios(id),
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_muestras_filtros ON muestras (estado, especie, procedencia, origen_municipio);

-- Asistente: solo se guarda el texto de preguntas que no se pudieron responder o que se marcaron como poco útiles.
CREATE TABLE IF NOT EXISTS chat_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    mensaje TEXT,                         -- NULL cuando la respuesta fue útil (no se guarda la conversación)
    entrada_id TEXT,                      -- id de la entrada de la base de conocimiento usada
    respondida INTEGER NOT NULL DEFAULT 1,
    util INTEGER,                         -- 1 útil, 0 poco útil, NULL sin valorar
    resuelta INTEGER NOT NULL DEFAULT 0,  -- el equipo ya agregó la respuesta
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Límite de mensajes del asistente por minuto. Vive en la base de datos (y no en memoria)
-- porque en Vercel cada petición puede atenderla una instancia distinta.
CREATE TABLE IF NOT EXISTS limite_uso (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_limite_uso ON limite_uso (usuario_id, ts);

-- Lecturas del colorímetro (CSV de Colorimetría). Se vinculan a la muestra por id_colorimetro (ej. Romero3.2.1).
CREATE TABLE IF NOT EXISTS lecturas_colorimetro (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    id_colorimetro TEXT NOT NULL,
    especie TEXT NOT NULL,
    individuo INTEGER,
    zona INTEGER,
    repeticion INTEGER,
    toma INTEGER,                       -- día de seguimiento (Toma_N del archivo)
    l REAL NOT NULL,
    a REAL NOT NULL,
    b REAL NOT NULL,
    espectro TEXT,                      -- JSON {"400": 3.19, ...} reflectancia por longitud de onda (nm)
    archivo_origen TEXT,
    muestra_id INTEGER REFERENCES muestras(id) ON DELETE SET NULL,
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Especies agregadas por el equipo desde la plataforma ("Otra, describir"). El catálogo base vive en data/especies.json.
CREATE TABLE IF NOT EXISTS especies_extra (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clave TEXT NOT NULL UNIQUE,
    nombre TEXT NOT NULL,
    grupo TEXT NOT NULL DEFAULT 'aromatica',      -- aromatica | fruta | otra
    cientifico TEXT,
    usuario_id INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Proveedores (módulo del dashboard original): de dónde vienen las muestras. Las muestras se unen por muestras.proveedor_id.
CREATE TABLE IF NOT EXISTS proveedores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL,
    nit TEXT, contacto TEXT, telefono TEXT, ciudad TEXT, notas TEXT,
    activo INTEGER NOT NULL DEFAULT 1,
    usuario_id INTEGER,
    creado TEXT NOT NULL DEFAULT (datetime('now'))
);
