from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from .models import ActivationKey, Profile


class ProfileAdminForm(forms.ModelForm):
    website_url = Profile._meta.get_field("website_url").formfield(assume_scheme="https")
    avatar = Profile._meta.get_field("avatar").formfield(assume_scheme="https")

    class Meta:
        model = Profile
        fields = [
            "user",
            "gender",
            "country",
            "city",
            "website_name",
            "website_url",
            "birthdate",
            "avatar",
            "last_visit",
            "theme",
        ]


class ProfileAdmin(admin.ModelAdmin):  # pragma: no cover
    form = ProfileAdminForm
    actions = ("reset_theme",)
    list_display = ("user", "gender", "country", "birthdate", "last_visit", "theme")
    search_fields = ("user__username", "country")
    date_hierarchy = "last_visit"
    list_editable = ("theme",)
    list_filter = ("theme",)

    @admin.action(description="Réinitialiser le thème", permissions=["change"])
    def reset_theme(self, request, queryset):
        """
        Unset the theme of the selected profiles, which then use the default one.
        """
        count = queryset.update(theme=None)
        self.message_user(request, f"Thème réinitialisé pour {count} profil(s).", messages.SUCCESS)


class InlineProfileAdmin(admin.StackedInline):  # pragma: no cover
    model = Profile
    form = ProfileAdminForm
    can_delete = False


class UserAdmin(BaseUserAdmin):  # pragma: no cover
    inlines = (InlineProfileAdmin,)
    actions = ("reset_theme",)
    list_display = ("username", "email", "date_joined", "last_login", "is_active", "theme")
    list_filter = ("is_active", "is_staff", "profile__theme")
    list_select_related = ("profile",)
    search_fields = ["username", "email"]
    date_hierarchy = "date_joined"

    @admin.display(description="Thème", ordering="profile__theme")
    def theme(self, user):
        return user.profile.get_theme_display()

    @admin.action(description="Réinitialiser le thème", permissions=["change"])
    def reset_theme(self, request, queryset):
        """
        Unset the theme of the selected users, who then use the default one.
        """
        count = Profile.objects.filter(user__in=queryset).update(theme=None)
        self.message_user(request, f"Thème réinitialisé pour {count} utilisateur(s).", messages.SUCCESS)


class ActivationKeyAdmin(admin.ModelAdmin):  # pragma: no cover
    actions = ["activate_users", "resend_activation_email", "clean", "revoke"]
    list_display = ("user", "has_expired")
    raw_id_fields = ["user"]
    search_fields = ("user__username", "user__email")

    @admin.action(description="Activer les comptes")
    def activate_users(self, request, queryset):
        """
        Activates the selected users, if they are not already
        activated.
        """
        for profile in queryset:
            ActivationKey.objects.activate_user(profile.key)

    @admin.action(description="Nettoyer les clés expirées")
    def clean(self, request, queryset):
        """
        Clean the selected keys if they are expired.
        """
        for key in queryset:
            if key.has_expired():
                key.user.delete()
                key.delete()

    @admin.action(description="Annuler l'inscription")
    def revoke(self, request, queryset):
        """
        Delete the selected keys and users.
        """
        for key in queryset:
            key.user.delete()
            key.delete()

    @admin.action(description="Renvoyer l'e-mail d'activation")
    def resend_activation_email(self, request, queryset):
        """
        Re-sends activation emails for the selected users.

        Note that this will *only* send activation emails for users
        who are eligible to activate; emails will not be sent to users
        whose activation keys have expired or who have already
        activated.
        """
        for profile in queryset:
            if not profile.has_expired():
                profile.send_activation_email()


admin.site.register(Profile, ProfileAdmin)
admin.site.register(ActivationKey, ActivationKeyAdmin)
admin.site.unregister(User)
admin.site.register(User, UserAdmin)
