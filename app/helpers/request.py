def is_incognito(request):
    """Returns True if the current session is an incognito session"""
    if not hasattr(request, "user") or not request.user.is_authenticated:
        return True

    session = getattr(request, "session", None)
    return True if session is None else session.get("incognito", True)
