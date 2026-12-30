# Emil Kade photography portfolio

Run `docker compose up -d --build` from this directory. The default HTTP port is 80, so use http://SERVER_IP/ for the portfolio and http://SERVER_IP/admin for the administrator login. Default credentials are admin / password.

Before exposing the server publicly, copy .env.example to .env, set a strong ADMIN_PASSWORD and POSTGRES_PASSWORD, use HTTPS with a reverse proxy, and set COOKIE_SECURE=true once HTTPS is active. If port 80 is occupied, configure HTTP_PORT=8080; then append :8080 to the URLs. Use a URL-safe database password (letters/numbers). Restart with docker compose up -d after changing credentials. PostgreSQL initializes its password only on creation of its volume; change an existing database password through PostgreSQL too if needed.

The admin can upload JPEG/PNG/WebP photos (8 MB by default, configurable to 1–40 MB via the MAX_UPLOAD_MB environment variable and optimized on the server), edit captions/categories, add or delete categories (affected photos become uncategorized), reorder, publish/unpublish, remove photos, and update homepage text/contact, site name, sidebar subtitle and footer, admin subtitle, and About/Photography descriptions. The optional Instagram profile link can be configured under Site content; leave it blank to hide it. Films is disabled by default and Contact is enabled by default; both can be toggled under Site content in the admin panel. Existing database content is preserved when these fields are introduced. Public likes use a per-browser signed session and database counts. The initial sample photos are bundled. Draft uploaded photos are accessible only to administrators.

The database and uploaded files live in Docker named volumes. Back up both volumes. docker compose down preserves them; docker compose down -v deletes them. Default credentials are for initial local setup. This build uses Flask-Login for administrator authentication and Flask-WTF for global CSRF protection. Admin session identifiers are stored in the database with a one-hour absolute expiry and revoked on logout. Changing the configured username or password invalidates prior sessions. Login attempt limits and server-side authorization remain in place. MFA is not implemented.

Local development can run `pip install -r requirements.txt` and `python app.py` (port 8080, SQLite fallback). Docker Compose uses PostgreSQL.

## Updating an existing installation

Run `./update.sh` from the repository. It pulls the configured Git upstream using a fast-forward-only pull, validates the existing Compose configuration, rebuilds the application image, and starts the services. It uses sudo for Docker if necessary. Your local .env and Compose edits are preserved unless Git detects a conflict, in which case the script stops before deploying. Named volumes are preserved.

The adaptive gallery is experimental and disabled by default. Enable it under Admin → Site content → Experimental features, then save content.

## Backend structure

The entry point is `app.py` (Gunicorn still loads `app:app`). The `portfolio/` package contains:

- `__init__.py` — Flask application factory, extension initialization, and security headers.
- `config.py` — environment configuration and persistent storage paths.
- `db.py` — database access, initialization, and content migration.
- `content.py` — content defaults and validation.
- `auth.py` — administrator credentials, Flask-Login callbacks, throttling, and session revocation.
- `admin.py` — dashboard and authenticated portfolio editing API.
- `public.py` — public portfolio pages.
- `photos.py` — uploads, media authorization, and responsive image previews.
- `likes.py` — visitor identity and like counts.

On the first start after this refactor, the app creates the admin session table automatically. Existing content, photo files, likes, and database tables are retained. Administrators must sign in again; previously issued admin cookies are no longer accepted.

To change the per-photo upload limit, set `MAX_UPLOAD_MB=16` (or another whole number from 1 to 40) in the server’s .env and recreate the portfolio service with `docker compose up -d`. The limit is enforced on the server and displayed in the admin upload dialog.

Public photograph surfaces disable context menus and drag-to-save gestures. Photo routes also reject direct browser navigation requests when the browser provides Fetch Metadata headers. These controls discourage casual saving; browser developer tools, screenshots, and external tools can still access media displayed on a page.
