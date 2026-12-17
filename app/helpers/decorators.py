from functools import wraps


def signal_ignore_fixture(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        # Signals sent while loading fixtures are flagged as raw
        if kwargs.get("raw", False):
            return None
        return f(*args, **kwargs)

    return wrapper
