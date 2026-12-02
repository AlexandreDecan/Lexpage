from settings_dev import *
from settings_env import cache_from_env, database_from_env


MINIFY_JS = MINIFY_CSS = True

DATABASES = database_from_env()
CACHES = cache_from_env()
