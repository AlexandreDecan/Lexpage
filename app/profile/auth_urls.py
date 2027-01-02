from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from commons.context_processors import global_settings

from .forms import MyPasswordChangeForm, MyPasswordResetForm, MyPasswordSetForm
from .views import LoginView

# Auth based
urlpatterns = [
    path("login/", LoginView.as_view(), name="auth_login"),
    path("logout/", auth_views.LogoutView.as_view(template_name="profile/logout.html"), name="auth_logout"),
    path(
        "password/change/",
        auth_views.PasswordChangeView.as_view(
            template_name="profile/password_change.html",
            success_url=reverse_lazy("auth_password_change_done"),
            form_class=MyPasswordChangeForm,
        ),
        name="auth_password_change",
    ),
    path(
        "password/change/done/",
        auth_views.PasswordChangeDoneView.as_view(template_name="profile/password_change_done.html"),
        name="auth_password_change_done",
    ),
    path(
        "password/reset/",
        auth_views.PasswordResetView.as_view(
            template_name="profile/password_reset.html",
            success_url=reverse_lazy("auth_login"),
            extra_context={"password_reset": True},
            email_template_name="profile/password_reset_email.txt",
            subject_template_name="profile/password_reset_subject.txt",
            extra_email_context=global_settings(),
            form_class=MyPasswordResetForm,
        ),
        name="auth_password_reset",
    ),
    path(
        "password/reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="profile/password_reset_confirm.html",
            success_url=reverse_lazy("auth_password_reset_complete"),
            form_class=MyPasswordSetForm,
        ),
        name="auth_password_reset_confirm",
    ),
    path(
        "password/reset/done/",
        auth_views.PasswordResetCompleteView.as_view(template_name="profile/password_reset_complete.html"),
        name="auth_password_reset_complete",
    ),
]
