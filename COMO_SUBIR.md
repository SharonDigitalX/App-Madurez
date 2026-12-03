# Cómo subir y COMPROBAR que está la versión nueva (v9)

1. En GitHub, dentro de la carpeta del proyecto (la que contiene `index.py`, `public/`, `app/`, `data/`), **reemplace todo** con el contenido de este ZIP.
   Cuidado: no deje una carpeta `madurez-app` dentro de otra `madurez-app`; `index.py` debe quedar junto a `public/`.
2. En Vercel → Deployments: el último debe decir **Ready** y mostrar su commit. Si dice **Error**, esa versión NO está en línea (sigue la anterior).
3. Abra `https://SU-APP.vercel.app/api/salud`. Debe incluir `"app": "v9"` y `"ok": true`. Si no aparece `"app"`, el despliegue no tomó los archivos nuevos.
4. Abra la app: abajo a la derecha de cualquier pantalla se lee **v9**. Con Ctrl+Shift+R si ve otra cosa.
5. Entre con el administrador → Dashboard → «Sincronizar base de Colorimetría» (una vez).
