import datetime

from commons.widgets import DateInput
from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, SetPasswordForm
from django.contrib.auth.models import User
from django_recaptcha.fields import ReCaptchaField
from django_recaptcha.widgets import ReCaptchaV2Checkbox
from helpers.dates import today

from .email_change import is_email_available
from .models import Profile

user_fields = ["first_name", "last_name", "email"]
profile_fields = ["gender", "birthdate", "country", "city", "website_name", "website_url", "theme", "avatar"]


class ActivationForm(forms.Form):
    username = forms.CharField(required=True, label="Nom d'utilisateur")
    key = forms.CharField(
        required=True,
        label="Clé d'activation",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code"}),
    )


class MyPasswordChangeForm(PasswordChangeForm):
    new_password1 = forms.CharField(
        widget=forms.PasswordInput, required=True, label="Nouveau mot de passe", min_length=8
    )


class MyPasswordSetForm(SetPasswordForm):
    new_password1 = forms.CharField(
        widget=forms.PasswordInput, required=True, label="Nouveau mot de passe", min_length=8
    )


class ChangeProfileForm(forms.ModelForm):
    first_name = forms.CharField(max_length=30, required=False, label="Prénom")
    last_name = forms.CharField(
        max_length=30, required=False, label="Nom", help_text="Cette information ne sera pas affichée publiquement."
    )
    email = forms.EmailField(
        label="Adresse e-mail",
        required=True,
        help_text=(
            "Cette information ne sera pas affichée publiquement. En cas de changement, un lien de confirmation est "
            "envoyé à la nouvelle adresse."
        ),
    )
    website_url = Profile._meta.get_field("website_url").formfield(assume_scheme="https")
    avatar = Profile._meta.get_field("avatar").formfield(assume_scheme="https")

    birthdate = forms.DateField(
        required=False,
        label="Date de naissance",
        widget=DateInput(),
        help_text=Profile._meta.get_field("birthdate").help_text,
    )

    avatar_file = forms.FileField(
        required=False,
        label="Envoyer un avatar depuis votre disque",
        help_text=(
            "Vous pouvez envoyer un avatar depuis votre disque. Il doit s'agir d'un fichier image, en .gif, .jpg "
            "ou .png. Votre ancien avatar sera automatiquement effacé et remplacé par le nouvel avatar."
        ),
    )

    class Meta:
        model = Profile
        fields = user_fields + profile_fields + ["avatar_file"]

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_email(self):
        email = self.cleaned_data["email"]
        # An unchanged address is always accepted: old accounts may share the same one.
        if self.user and email != self.user.email and not is_email_available(self.user, email):
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return email

    def clean_avatar(self):
        # En production (SITE_SCHEME == "https"), seules les adresses https:// sont acceptées (contenu mixte). En
        # développement, l'URL d'un avatar envoyé est en http://, donc http et https sont acceptés. Cette règle est
        # dans le formulaire et non dans le modèle : un validateur du champ dépendant de SITE_SCHEME rendrait les
        # migrations différentes selon les réglages.
        avatar = self.cleaned_data["avatar"]
        # Si un fichier est envoyé, l'adresse saisie est remplacée par celle du fichier (voir la vue) : ne pas
        # bloquer l'utilisateur dont l'ancien avatar est en http://.
        if avatar and not self.files.get("avatar_file"):
            allowed = ("https://",) if settings.SITE_SCHEME == "https" else ("http://", "https://")
            if not avatar.lower().startswith(allowed):
                if settings.SITE_SCHEME == "https":
                    raise forms.ValidationError("L'adresse de l'avatar doit débuter par https://.")
                raise forms.ValidationError("L'adresse de l'avatar doit débuter par http:// ou https://.")
        return avatar

    def clean_avatar_file(self):
        in_file = self.cleaned_data["avatar_file"]

        if not in_file:
            return None  # No file, no clean ^^
        extension = in_file.name.rsplit(".", 1)[-1]
        if extension not in ("jpg", "jpeg", "gif", "png"):
            raise forms.ValidationError("Les seules extensions autorisées sont .jpg, .jpeg, .png et .gif.")
        self.cleaned_data["avatar_file_ext"] = extension

        if in_file.size > 512 * 1024:
            raise forms.ValidationError("L'image doit être inférieure à 512ko.")

        return self.cleaned_data["avatar_file"]

    def clean_birthdate(self):
        if self.cleaned_data["birthdate"]:
            if (self.cleaned_data["birthdate"] > today() - datetime.timedelta(365 * 5)) or (
                self.cleaned_data["birthdate"] < today() - datetime.timedelta(365 * 100)
            ):
                raise forms.ValidationError("La date choisie n'est pas cohérente.")
        return self.cleaned_data["birthdate"]


class EmailConfirmForm(forms.Form):
    password = forms.CharField(
        label="Mot de passe",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, *args, user, email, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.email = email

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("Le mot de passe est incorrect.")
        return password

    def clean(self):
        # The address may have been taken since the link was sent.
        if not is_email_available(self.user, self.email):
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return self.cleaned_data


class LoginForm(AuthenticationForm):
    remember_me = forms.BooleanField(initial=True, required=False, label="Rester connecté")
    incognito = forms.BooleanField(
        initial=False,
        required=False,
        label="Mode incognito",
        help_text="Cacher ma présence dans la liste des connectés.",
    )


class RegistrationForm(forms.Form):
    username = forms.RegexField(
        regex=r"^[\w.@+_-]+$",
        min_length=3,
        max_length=20,
        required=True,
        label="Nom d'utilisateur",
        error_messages={
            "invalid": "Ce champ ne peut contenir que des lettres, des nombres et les caractères @/./+/-/_."
        },
    )
    email = forms.EmailField(label="E-mail", required=True)
    password1 = forms.CharField(widget=forms.PasswordInput, required=True, label="Mot de passe", min_length=8)
    password2 = forms.CharField(widget=forms.PasswordInput, required=True, label="Confirmation")
    captcha = ReCaptchaField(widget=ReCaptchaV2Checkbox(api_params={"hl": "fr"}))

    def clean_username(self):
        if User.objects.filter(username__iexact=self.cleaned_data["username"]).exists():
            raise forms.ValidationError("Ce nom d'utilisateur est déjà utilisé.")
        return self.cleaned_data["username"]

    def clean_email(self):
        if User.objects.filter(email__iexact=self.cleaned_data["email"]).exists():
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return self.cleaned_data["email"]

    def clean(self):
        password1, password2 = self.cleaned_data.get("password1"), self.cleaned_data.get("password2")
        if password1 is not None and password2 is not None and password1 != password2:
            raise forms.ValidationError("Les mots de passe ne correspondent pas.")
        return self.cleaned_data
