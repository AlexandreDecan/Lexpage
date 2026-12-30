from django.contrib import admin, messages

from .models import BlogPost


class PostAdmin(admin.ModelAdmin):  # pragma: no cover
    list_display = ("title", "tags", "author", "date_created", "date_published", "status")
    readonly_fields = ("status",)

    search_fields = ("author__username", "title", "tags")
    autocomplete_fields = ("author", "approved_by")
    date_hierarchy = "date_published"

    list_editable = ("tags",)
    list_filter = ("status",)

    actions = ["approve", "publish", "hide"]
    exclude = ("slug",)

    def has_approve_permission(self, request):
        return request.user.has_perm("blog.can_approve")

    @admin.action(description="Valider les billets proposés", permissions=["approve"])
    def approve(self, request, queryset):
        self._change_status(request, queryset.submitted(), BlogPost.STATUS_APPROVED)

    @admin.action(description="Publier les billets", permissions=["approve"])
    def publish(self, request, queryset):
        queryset = queryset.exclude(status=BlogPost.STATUS_PUBLISHED)
        self._change_status(request, queryset, BlogPost.STATUS_PUBLISHED)

    @admin.action(description="Masquer les billets publiés", permissions=["approve"])
    def hide(self, request, queryset):
        self._change_status(request, queryset.published(), BlogPost.STATUS_HIDDEN)

    def _change_status(self, request, queryset, status):
        posts = list(queryset)
        for post in posts:
            post.change_status(request.user, status)
        self.message_user(request, f"État modifié pour {len(posts)} billet(s).", messages.SUCCESS)


admin.site.register(BlogPost, PostAdmin)
