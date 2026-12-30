from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from .models import ActivationKey, Profile


class ProfileAdmin(admin.ModelAdmin):  # pragma: no cover
    actions = ("reset_theme",)
    list_display = ("user", "gender", "country", "birthdate", "last_visit", "theme")
    search_fields = ("user__username", "country")
    autocomplete_fields = ("user",)
    date_hierarchy = "last_visit"
    list_editable = ("theme",)
    list_filter = ("theme",)

    @admin.action(description="Réinitialiser le thème", permissions=["change"])
    def reset_theme(self, request, queryset):
        """
        Unset the theme of the selected profiles, which then use the default one.
        """
        count = queryset.update(theme="")
        self.message_user(request, f"Thème réinitialisé pour {count} profil(s).", messages.SUCCESS)


class InlineProfileAdmin(admin.StackedInline):  # pragma: no cover
    model = Profile
    can_delete = False


class UserAdmin(BaseUserAdmin):  # pragma: no cover
    inlines = (InlineProfileAdmin,)
    actions = ("reset_theme",)
    list_display = ("username", "email", "date_joined", "last_login", "is_active", "theme")
    list_filter = ("is_active", "is_staff", "profile__theme")
    list_select_related = ("profile",)
    search_fields = ["username", "email"]
    date_hierarchy = "date_joined"

    def get_inlines(self, request, obj):
        # The profile of a new user is created by a signal: it can only be edited afterwards
        return self.inlines if obj else ()

    @admin.display(description="Thème", ordering="profile__theme")
    def theme(self, user):
        return user.profile.get_theme_display() or None

    @admin.action(description="Réinitialiser le thème", permissions=["change"])
    def reset_theme(self, request, queryset):
        """
        Unset the theme of the selected users, who then use the default one.
        """
        count = Profile.objects.filter(user__in=queryset).update(theme="")
        self.message_user(request, f"Thème réinitialisé pour {count} utilisateur(s).", messages.SUCCESS)


class ActivationKeyAdmin(admin.ModelAdmin):  # pragma: no cover
    actions = ["activate_users", "resend_activation_email", "clean", "revoke"]
    list_display = ("user", "has_expired")
    autocomplete_fields = ("user",)
    search_fields = ("user__username", "user__email")

    def _valid_keys(self, request, queryset):
        """
        Return the selected keys that can still be used, and warn about the other ones.
        """
        keys = [key for key in queryset if not key.has_expired()]
        if expired := len(queryset) - len(keys):
            self.message_user(request, f"{expired} clé(s) expirée(s) ignorée(s).", messages.WARNING)
        return keys

    @admin.action(description="Activer les comptes", permissions=["change"])
    def activate_users(self, request, queryset):
        """
        Activates the selected users, if they are not already
        activated.
        """
        keys = self._valid_keys(request, queryset)
        for key in keys:
            key.activate()
        self.message_user(request, f"{len(keys)} compte(s) activé(s).", messages.SUCCESS)

    @admin.action(description="Nettoyer les clés expirées", permissions=["delete"])
    def clean(self, request, queryset):
        """
        Clean the selected keys if they are expired.
        """
        queryset.delete_expired()

    @admin.action(description="Annuler l'inscription", permissions=["delete"])
    def revoke(self, request, queryset):
        """
        Delete the selected keys and users. The key of a user that was activated by other means may still exist.
        """
        for key in queryset.filter(user__is_active=False):
            key.user.delete()
            key.delete()

    @admin.action(description="Renvoyer l'e-mail d'activation", permissions=["change"])
    def resend_activation_email(self, request, queryset):
        """
        Re-sends activation emails for the selected users.

        Note that this will *only* send activation emails for users
        who are eligible to activate; emails will not be sent to users
        whose activation keys have expired or who have already
        activated.
        """
        keys = self._valid_keys(request, queryset)
        for key in keys:
            key.send_activation_email()
        self.message_user(request, f"E-mail envoyé à {len(keys)} membre(s).", messages.SUCCESS)


admin.site.register(Profile, ProfileAdmin)
admin.site.register(ActivationKey, ActivationKeyAdmin)
admin.site.unregister(User)
admin.site.register(User, UserAdmin)
