import os


def database_from_env(conn_max_age=None, conn_health_checks=None):
    """
    Build DATABASES from POSTGRES_* variables. The optional arguments are only added to the
    configuration when provided, so existing callers keep the exact same behaviour.
    """
    config = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("POSTGRES_DB", "appdb"),
            "USER": os.environ.get("POSTGRES_USER", "postgres"),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
            "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
            "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        }
    }
    if conn_max_age is not None:
        config["default"]["CONN_MAX_AGE"] = conn_max_age
    if conn_health_checks is not None:
        config["default"]["CONN_HEALTH_CHECKS"] = conn_health_checks
    return config


def cache_from_env():
    return {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": "redis://{}".format(os.environ.get("REDIS_LOCATION", "127.0.0.1:6379")),
        }
    }
