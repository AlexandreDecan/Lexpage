from django.conf import settings
from django.contrib import admin
from django.contrib.flatpages.views import flatpage
from django.urls import include, path

from views import homepage

admin.site.site_header = admin.site.site_title = f"Administration de {settings.SITE_NAME}"

urlpatterns = [
    # Applications URLs
    path("accounts/", include("profile.auth_urls")),
    path("registration/", include("profile.register_urls")),
    path("profile/", include("profile.urls")),
    path("slogan/", include("slogan.urls")),
    path("events/", include("events.urls")),
    path("minichat/", include("minichat.urls")),
    path("posts/", include("blog.urls")),
    path("messaging/", include("messaging.urls")),
    path("board/", include("board.urls")),
    path("notifications/", include("notifications.urls")),
    path("aldp/", include("aldp.urls")),
    # Specific URLs
    path("", homepage, name="homepage"),
    path("search/", include("commons.urls_search")),
    path("markup/", include("commons.urls_markup")),
    path("about/", flatpage, {"url": "/about/"}, name="about"),
    # Django admin URLs
    path("admin/", admin.site.urls),
    # Flatpages URLs
    path("pages/", include("django.contrib.flatpages.urls")),
]
