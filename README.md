# SaltaRutas LIVE
Base funcional inicial para información vial provincial, mapa, reportes ciudadanos y moderación.

## Ejecutar en Windows
1. `python -m venv .venv`
2. `.venv\Scripts\activate`
3. `pip install -r requirements.txt`
4. Copiar `.env.example` a `.env` y cambiar secretos (cargar variables en la terminal o usar python-dotenv).
5. `flask --app app create-admin`
6. `flask --app app run`

## Render
Build: `pip install -r requirements.txt`
Start: `gunicorn app:app`
El `render.yaml` define PostgreSQL y solicita `ADMIN_USERNAME` y `ADMIN_PASSWORD`. Render genera `SECRET_KEY`. En el primer arranque, la aplicación crea automáticamente el usuario administrador si esas dos variables están configuradas y el usuario todavía no existe. Por seguridad, no cambia la contraseña de una cuenta ya creada; para cambiarla hay que implementar un procedimiento de recuperación o actualización controlada.

## Incluye
- Mapa Leaflet con OpenStreetMap.
- Envío de reportes con coordenadas opcionales; nacen como Pendiente.
- Panel de personal autorizado; revisión de reportes y gestión de alertas.
- Auditoría básica de acciones administrativas.
- Páginas de fuentes y propuesta institucional.
- SQLite local y PostgreSQL mediante `DATABASE_URL`.

## Límites
No se integra automáticamente con Vialidad o SMN en esta primera versión. La página pública no declara rutas habilitadas/cortadas. El mapa base no informa transitabilidad. Antes de abrir a gran escala, añadir protección CSRF, rate limiting, CAPTCHA, pruebas automatizadas, almacenamiento de imágenes y protocolo operativo de verificación.
