from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView as DefaultLoginView
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from django.views.generic import ListView
from django.views.generic.base import TemplateView
from django.views.generic.edit import FormView

from notifications.models import Notification

from .email_change import EXPIRATION_DAYS, read_token, send_confirmation_email
from .forms import (
    ActivationForm,
    ChangeProfileForm,
    EmailConfirmForm,
    LoginForm,
    RegistrationForm,
    profile_fields,
    user_fields,
)
from .models import ActivationKey, ActiveUser, Profile


class ProfileChangeView(LoginRequiredMixin, FormView):
    form_class = ChangeProfileForm
    template_name = "profile/profile_edit.html"

    def get_initial(self):
        user = self.request.user
        profile = Profile.objects.get(user=user)
        return {field: getattr(user, field) for field in user_fields} | {
            field: getattr(profile, field) for field in profile_fields
        }

    def get_form_kwargs(self):
        return super().get_form_kwargs() | {"user": self.request.user}

    def form_valid(self, form):
        user = self.request.user
        profile = Profile.objects.get(user=user)

        for field in user_fields:
            if field != "email":  # Changed by EmailConfirmView, once confirmed
                setattr(user, field, form.cleaned_data[field])
        for field in profile_fields:
            setattr(profile, field, form.cleaned_data[field])

        # Uploaded avatar handling
        if form.cleaned_data["avatar_file"]:
            image_file = form.cleaned_data["avatar_file"]
            file_relative_path = f"images/avatars/{self.request.user.get_username()}.upload"
            with Path(settings.STATIC_ROOT, file_relative_path).open("wb") as new_file:
                new_file.writelines(image_file.chunks())
            profile.avatar = f"{settings.SITE_SCHEME}://{settings.SITE_DOMAIN}{settings.STATIC_URL}{file_relative_path}"

        user.save()
        profile.save()

        messages.success(self.request, "Les informations de votre profil ont été mises à jour.")

        new_email = form.cleaned_data["email"]
        if new_email != user.email:
            send_confirmation_email(user, new_email)
            messages.info(
                self.request,
                f"Un lien de confirmation a été envoyé à {new_email}. Il est valable {EXPIRATION_DAYS} jours. "
                "D'ici là, votre adresse e-mail reste inchangée.",
            )

        return redirect("profile_edit")


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class EmailConfirmView(FormView):
    """
    Confirm a change of email address, with the link sent to the new address and the password of the account. No login
    is required, because the link may be opened in another browser.
    """

    form_class = EmailConfirmForm
    template_name = "profile/email_confirm.html"

    def dispatch(self, request, *args, **kwargs):
        change = read_token(kwargs["token"])
        if change is None:
            return render(request, self.template_name, {"validlink": False})
        self.account, self.new_email = change
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        return super().get_form_kwargs() | {"user": self.account, "email": self.new_email}

    def get_context_data(self, **kwargs):
        return super().get_context_data(validlink=True, account=self.account, new_email=self.new_email, **kwargs)

    def form_valid(self, form):
        self.account.email = self.new_email
        self.account.save(update_fields=["email"])
        messages.success(self.request, "Votre nouvelle adresse e-mail est confirmée.")
        return redirect("homepage")


class ProfileShowView(TemplateView):
    template_name = "profile/profile_show.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = get_object_or_404(ActiveUser, username=kwargs["username"])

        context["profile"] = user

        return context


class LoginView(DefaultLoginView):
    template_name = "profile/login.html"
    authentication_form = LoginForm

    def form_valid(self, form):
        response = super().form_valid(form)

        remember_me = form.cleaned_data["remember_me"]
        incognito = form.cleaned_data["incognito"]
        if not remember_me:
            self.request.session.set_expiry(0)
        self.request.session["incognito"] = incognito
        messages.success(self.request, f"Bienvenue {self.request.user.get_username()} !")

        return response


class ProfileListView(ListView):
    model = ActiveUser
    template_name = "profile/profile_list.html"
    context_object_name = "user_list"
    paginate_by = 25
    paginate_orphans = 5


class RegistrationView(FormView):
    form_class = RegistrationForm
    template_name = "profile/registration_form.html"

    def dispatch(self, *args, **kwargs):
        # Remove expired activation keys
        ActivationKey.objects.delete_expired()

        return super().dispatch(*args, **kwargs)

    def form_valid(self, form):
        # Create new user
        _, new_key = ActivationKey.objects.create_inactive_user(
            form.cleaned_data["username"], form.cleaned_data["email"], form.cleaned_data["password1"]
        )

        # Send email
        context = new_key.send_activation_email()

        return render(self.request, "profile/registration_complete.html", context)


class ActivationView(FormView):
    form_class = ActivationForm
    template_name = "profile/activation_confirm.html"

    def get_initial(self):
        # The link of the activation email provides the username
        return {"username": self.request.GET.get("username", "")}

    def form_valid(self, form):
        activated_user = ActivationKey.objects.activate_user(form.cleaned_data["username"], form.cleaned_data["key"])

        if activated_user:
            # Don't use a signal to handle this, because it will handle every User.save(), which occurs on EVERY page!
            Notification.objects.get_or_create(
                recipient=activated_user,
                title="Bienvenue sur Lexpage",
                description="Bienvenue sur Lexpage. Pensez à compléter votre profil et à choisir un avatar !",
                action=reverse("profile_edit"),
                app="profile",
                key="new",
            )
            return redirect("registration_activation_complete")
        return redirect("registration_activation_failed")
