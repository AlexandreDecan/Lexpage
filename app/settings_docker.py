from settings_dev import *
from settings_env import cache_from_env, database_from_env


ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
DATABASES = database_from_env()
CACHES = cache_from_env()
