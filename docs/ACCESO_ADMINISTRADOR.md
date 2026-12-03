# No puedo entrar como administrador: causas y solución

## Cómo funcionan las cuentas
- **No hay un administrador de fábrica ni una clave por defecto.**
- **El primer usuario que se registra queda como administrador;** todos los siguientes son investigadores.
- No existe todavía «recuperar contraseña».

## Causas más comunes (de más a menos probable)
1. **No existe ninguna cuenta y se intenta «Iniciar sesión».** Sale «Correo o contraseña incorrectos». Solución: pulse **Crear cuenta de investigador** (la primera cuenta queda como administrador).
2. **El primer usuario fue otra cuenta.** `python scripts/seed_demo.py` registra primero a `demo@uniminuto.edu.co`, que queda como administrador; quien se registra después es investigador. También ocurre si otra persona se registró antes en esa base de datos.
3. **Se olvidó la contraseña** o se usa otra base de datos distinta a la de las pruebas anteriores (`instance/madurez.db`, o la ruta de `MADUREZ_DB`).
4. **Con `MADUREZ_DOMINIO` definido** solo se aceptan correos de ese dominio al registrarse.
5. **Pantalla vieja guardada en el navegador:** F12 → Application → Service Workers → Unregister, y Ctrl+F5.

## Solución definitiva (sin entrar a la plataforma)
Desde la carpeta `madurez-app`, con el entorno virtual activado:
```
python scripts/administrar_usuarios.py listar
python scripts/administrar_usuarios.py crear-admin correo@uniminuto.edu.co "Nombre Apellido"
python scripts/administrar_usuarios.py promover correo@uniminuto.edu.co
python scripts/administrar_usuarios.py clave correo@uniminuto.edu.co
```
- `listar` muestra quién es administrador en esa base de datos.
- `crear-admin` crea una cuenta administradora nueva (pide la contraseña sin mostrarla).
- `promover` convierte una cuenta existente en administradora.
- `clave` cambia la contraseña de cualquier cuenta.

Para borrar todo y empezar de cero (se pierden los datos): cierre la plataforma, elimine la carpeta `instance/` y vuelva a ejecutar `python run.py`.
