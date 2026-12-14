from settings_dev import *

# Same database and cache as settings_dev (PostgreSQL and Redis, POSTGRES_* and REDIS_LOCATION), with
# minified static files as in production.
MINIFY_JS = MINIFY_CSS = True
