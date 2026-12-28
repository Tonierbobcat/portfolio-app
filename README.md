# Emil Kade photography portfolio

Run `docker compose up -d --build` from this directory. The default HTTP port is 80, so use http://SERVER_IP/ for the portfolio and http://SERVER_IP/admin for the administrator login. Default credentials are admin / password.

Before exposing the server publicly, copy .env.example to .env, set a strong ADMIN_PASSWORD and POSTGRES_PASSWORD, use HTTPS with a reverse proxy, and set COOKIE_SECURE=true once HTTPS is active. If port 80 is occupied, configure HTTP_PORT=8080; then append :8080 to the URLs. Use a URL-safe database password (letters/numbers). Restart with docker compose up -d after changing credentials. PostgreSQL initializes its password only on creation of its volume; change an existing database password through PostgreSQL too if needed.

The admin can upload JPEG/PNG/WebP photos (up to 5 MB, optimized on the server), edit captions/categories, add or delete categories (affected photos become uncategorized), reorder, publish/unpublish, remove photos, and update homepage text/contact, site name, sidebar subtitle and footer, admin subtitle, and About/Photography descriptions. The optional Instagram profile link can be configured under Site content; leave it blank to hide it. Films is disabled by default and Contact is enabled by default; both can be toggled under Site content in the admin panel. Existing database content is preserved when these fields are introduced. Public likes use a per-browser signed session and database counts. The initial sample photos are bundled. Draft uploaded photos are accessible only to administrators.

The database and uploaded files live in Docker named volumes. Back up both volumes. docker compose down preserves them; docker compose down -v deletes them. Default credentials are for initial local setup. This build has password authentication, CSRF tokens, session expiry, login attempt limits, and server-side authorization. MFA is not implemented.

Local development can run `pip install -r requirements.txt` and `python app.py` (port 8080, SQLite fallback). Docker Compose uses PostgreSQL.

## Updating an existing installation

Run `./update.sh` from the repository. It pulls the configured Git upstream using a fast-forward-only pull, validates the existing Compose configuration, rebuilds the application image, and starts the services. It uses sudo for Docker if necessary. Your local .env and Compose edits are preserved unless Git detects a conflict, in which case the script stops before deploying. Named volumes are preserved.

The adaptive gallery is experimental and disabled by default. Enable it under Admin → Site content → Experimental features, then save content.
