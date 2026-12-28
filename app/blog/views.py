import datetime

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.utils.html import format_html
from django.utils.timezone import now
from django.views.generic import ListView, RedirectView, TemplateView
from django.views.generic.dates import MonthArchiveView
from django.views.generic.edit import FormView

from notifications.models import Notification

from .forms import (
    QuickShareForm,
    SearchByTagsForm,
    StaffCreatePostForm,
    StaffEditPostForm,
    UserCreatePostForm,
    UserEditPostForm,
)
from .models import BlogPost

# ##################### NOTIFICATIONS


def notify_pending_new(user, post):
    """
    Send a notification to every user in BlogTeam.
    """
    recipients = User.objects.filter(groups__name="BlogTeam")
    for recipient in recipients:
        Notification.objects.get_or_create(
            recipient=recipient,
            title="Un billet est en attente de validation",
            description=format_html(
                "Le billet <em>{}</em> proposé par {} est en attente de validation.", post.title, post.author
            ),
            action=reverse("blog_pending_edit", kwargs={"pk": post.pk}),
            app="blog",
            key=f"pending-{post.pk}",
        )


def notify_pending_clean(user, post):
    """
    Remove the notifications related to the post that had been handled.
    """
    Notification.objects.filter(app="blog", key=f"pending-{post.pk}").delete()


def notify_pending_approve(user, post):
    """
    Warn the author that his post has been accepted EXCEPT if author = user.
    """
    notify_pending_clean(user, post)
    if post.author != user:
        Notification.objects.get_or_create(
            recipient=post.author,
            title="Votre billet a été accepté",
            description=format_html(
                "Le billet <em>{}</em> que vous avez proposé a été accepté par {} et sera prochainement publié.",
                post.title,
                user.get_username(),
            ),
            app="blog",
            key=f"validate-{post.pk}",
        )


def notify_pending_delete(user, post):
    """
    Warn the author that his post has been rejected EXCEPT if author = user.
    """
    notify_pending_clean(user, post)
    if post.author != user:
        Notification.objects.get_or_create(
            recipient=post.author,
            title="Votre billet a été refusé",
            description=format_html(
                "Le billet <em>{}</em> que vous avez proposé a été refusé par {}.", post.title, user.get_username()
            ),
            app="blog",
            key=f"validate-{post.pk}",
        )


# ################# VIEWS


class PostListView(MonthArchiveView):
    """
    Provide a monthly-based archive view.
    """

    queryset = BlogPost.objects.published()
    date_field = "date_published"
    make_object_list = True
    allow_empty = True
    template_name = "blog/list.html"
    context_object_name = "post_list"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["date_list"] = self.queryset.dates("date_published", "month")
        context["date_current"] = datetime.date(int(self.get_year()), int(self.get_month()), 1)
        return context


class PostShowView(TemplateView):
    """
    Provide a view for a single object.
    """

    template_name = "blog/show.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["post"] = get_object_or_404(BlogPost.objects.published(), pk=kwargs["pk"])
        return context


class PostCommentsView(RedirectView):
    """
    Redirect to the right view:
     - "Show post" if there's already a comment on it;
     - "Post comment" otherwise.
    """

    permanent = False

    def get_redirect_url(self, **kwargs):
        post = get_object_or_404(BlogPost.objects.published(), pk=kwargs["pk"])
        try:
            return reverse_lazy(
                "board_thread_show",
                kwargs={"thread": post.blogboardlink.thread.pk, "slug": post.blogboardlink.thread.slug},
            )
        except ObjectDoesNotExist:
            return reverse_lazy("board_create_for_post", kwargs={"post": post.pk})


class DraftPostListView(LoginRequiredMixin, ListView):
    """
    Provide a list of drafts for the current user.
    """

    template_name = "blog/draft_list.html"
    context_object_name = "post_list"

    def get_queryset(self):
        return BlogPost.objects.drafts().filter(author=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["pending_list"] = BlogPost.objects.filter(
            author=self.request.user, status__in=(BlogPost.STATUS_SUBMITTED, BlogPost.STATUS_APPROVED)
        ).by_priority()
        return context


def _handle_status(request, post, action):
    """
    Shortcut function that provide a quick and dirty way to update
    the status of a post based on a given action. Notice that most of the
    logical behavior is in Post.change_status().

    This function also displays a success message to the user AND
    send a notification through the system (see Notification.notify).
    """

    # Clean the notifications if post.pk exists, ie. if it is already saved
    # in the database and thus, if it has already generated notifications.
    if post.pk is not None:
        notify_pending_clean(request.user, post)

    if action == UserCreatePostForm.ACTION_DELETE:
        notify_pending_delete(request.user, post)
        post.delete()
        messages.success(request, "Le billet a été supprimé définitivement.")
    elif action == UserCreatePostForm.ACTION_DRAFT:
        post.change_status(request.user, BlogPost.STATUS_DRAFT)
        messages.success(request, "Le billet a été sauvegardé dans vos brouillons.")
    elif action == UserCreatePostForm.ACTION_SUBMIT:
        post.change_status(request.user, BlogPost.STATUS_SUBMITTED)
        notify_pending_new(request.user, post)
        messages.success(request, "Le billet va être soumis aux modérateurs.")
    elif action == UserCreatePostForm.ACTION_APPROVE:
        # Only notify if the post wasn't yet accepted
        already_approved = post.status == BlogPost.STATUS_APPROVED
        # Change status before doing the notification so that "pk" is always available
        post.change_status(request.user, BlogPost.STATUS_APPROVED)
        if not already_approved:
            notify_pending_approve(request.user, post)
        messages.success(request, "Le billet a été approuvé pour la publication.")
    elif action == UserCreatePostForm.ACTION_PUBLISH:
        post.change_status(request.user, BlogPost.STATUS_PUBLISHED)
        messages.success(request, "Le billet est maintenant publié.")
    else:
        messages.warning(request, "Action invalide sur ce billet.")


class QuickShareCreateView(LoginRequiredMixin, FormView):
    """
    Provide form handling to create a quickshare, ie. a blogpost that is created
    from a single charfield.
    """

    template_name = "blog/quickshare_create.html"
    form_class = QuickShareForm
    success_url = reverse_lazy("homepage")

    def form_valid(self, form):
        data = form.cleaned_data
        queued = "queue" in self.request.POST

        post = BlogPost(
            title=data["title"],
            author=self.request.user,
            tags=" ".join(data["tags"]),
            abstract=data["content"],
            priority=BlogPost.PRIORITY_HIGH if queued else BlogPost.PRIORITY_VERY_HIGH,
            date_published=now(),
        )
        post.save()

        if queued:
            post.change_status(self.request.user, BlogPost.STATUS_APPROVED)
            messages.success(self.request, "Le lien que vous avez partagé a été mis en attente pour publication.")
        else:
            post.change_status(self.request.user, BlogPost.STATUS_PUBLISHED)
            messages.success(self.request, "Le lien que vous avez partagé est maintenant publié.")

        return super().form_valid(form)


class PostCreateView(LoginRequiredMixin, FormView):
    """
    Provide a form that can be used to create a new post.
    Notice that this view can receive a pair title/url by GET.
    """

    template_name = "blog/draft_create.html"
    form_class = UserCreatePostForm
    success_url = reverse_lazy("blog_draft_list")

    def get_form_class(self):
        # Use another form if the user has permission.
        return StaffCreatePostForm if self.request.user.has_perm("blog.can_approve") else UserCreatePostForm

    def get_initial(self):
        initial = {}
        # Check for title/url in GET, and populate the form accordingly
        if "title" in self.request.GET and "url" in self.request.GET:
            initial["title"] = self.request.GET["title"]
            link = f"[{self.request.GET['title']}]({self.request.GET['url']})"
            initial["abstract"] = link
        return initial

    def form_valid(self, form):
        data = form.cleaned_data
        post = BlogPost(
            title=data["title"],
            author=self.request.user,
            tags=data["tags"],
            abstract=data["abstract"],
            text=data["text"],
            priority=data["priority"],
        )
        _handle_status(self.request, post, data["action"])
        post.save()
        return super().form_valid(form)


class PostEditView(LoginRequiredMixin, FormView):
    """
    General view that provide a form to modify a post.
    """

    template_name = "blog/post_edit.html"
    form_class = UserEditPostForm
    success_url = None

    def get_success_url(self):
        # Yeah, I know that blog_post_show will fail if current status is
        # not PUBLISHED...
        return reverse_lazy("blog_post_show", kwargs={"pk": self.kwargs["pk"]})

    @cached_property
    def blogpost(self):
        post = get_object_or_404(BlogPost, pk=self.kwargs["pk"])
        if not post.can_be_viewed_by(self.request.user):
            # Raise 404, do not expose that this id exists with 403
            raise Http404
        return post

    def get_initial(self):
        return {
            "title": self.blogpost.title,
            "tags": self.blogpost.tags,
            "abstract": self.blogpost.abstract,
            "text": self.blogpost.text,
            "priority": self.blogpost.priority,
            "action": self.blogpost.status,
        }

    def get_context_data(self, *args, **kwargs):
        context = super().get_context_data(*args, **kwargs)
        context["post"] = self.blogpost
        return context

    def get_form_class(self):
        # Change the form if user has permission...
        return StaffEditPostForm if self.request.user.has_perm("blog.can_approve") else self.form_class

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if (
            not self.request.user.has_perm("blog.can_approve")
            and self.blogpost.is_quickshare()
            and self.blogpost.status == BlogPost.STATUS_PUBLISHED
        ):
            form.fields["action"].choices = [(form.ACTION_PUBLISH, "Modifier le billet")]
            form.fields["action"].value = form.ACTION_PUBLISH
        return form

    def form_valid(self, form):
        data = form.cleaned_data
        post = self.blogpost
        post.title = data["title"]
        post.tags = data["tags"]
        post.abstract = data["abstract"]
        post.text = data["text"]
        post.priority = data["priority"]
        _handle_status(self.request, post, data["action"])

        return super().form_valid(form)


class DraftPostEditView(PostEditView):
    """
    Provide a form to edit a post, in the case of a draft.
    """

    template_name = "blog/draft_edit.html"
    success_url = None

    def get_success_url(self):
        return reverse_lazy("blog_draft_list")


class PendingPostListView(PermissionRequiredMixin, TemplateView):
    """
    Provide a list of posts for the staff.
    """

    permission_required = "blog.can_approve"
    template_name = "blog/pending_list.html"

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            # Raise 404 rather than 403, as for the other views restricted to the staff
            raise Http404
        return super().handle_no_permission()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["post_submitted"] = BlogPost.objects.submitted()
        context["post_approved"] = BlogPost.objects.approved()
        return context


class PendingPostEditView(PostEditView):
    """
    Provide a form to edit a post, in the case of a pending post.
    """

    template_name = "blog/pending_edit.html"
    success_url = None

    def get_success_url(self):
        # The author of a draft can use this view too, but cannot see the list of pending posts
        if self.request.user.has_perm("blog.can_approve"):
            return reverse_lazy("blog_pending_list")
        return reverse_lazy("blog_draft_list")


class TagListView(ListView):
    """
    Provide a list of tags that can be used to filter the list of
    posts. Notice that this view also provides a list of posts accordingly.
    """

    template_name = "blog/list_tags.html"
    context_object_name = "post_list"
    paginate_by = 10
    paginate_orphans = 2
    allow_empty = True
    queryset = None

    def get_queryset(self):
        queryset = BlogPost.objects.published()
        for tag in self.searched_tags:
            # Will fail with SQLite!!
            queryset = queryset.filter(tags__iregex=f"[[:<:]]{tag.lower()}[[:>:]]")

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # context now has a key 'post_list' with the right queryset

        context["tag_list"] = BlogPost.objects.published().get_tags_list(relative=True)
        context["post_number"] = sum(number for _, number in context["tag_list"])
        context["searched_tags"] = self.searched_tags
        context["searched_tags_raw"] = "+".join(self.searched_tags)

        context["form"] = self.form
        return context

    def post(self, request, *args, **kwargs):
        return self.get(request, *args, **kwargs)

    def dispatch(self, request, *args, **kwargs):
        self.searched_tags = self.kwargs["taglist"].split("+") if self.kwargs["taglist"] else []

        # Form handling
        if request.method == "POST":
            form = SearchByTagsForm(request.POST)
            if form.is_valid():
                new_searched_tags = form.cleaned_data["tags"].replace(" ", "+")
                return redirect("blog_tags", taglist=new_searched_tags)
            self.form = form
        else:
            # Prepopulate form with current tags
            self.form = SearchByTagsForm({"tags": " ".join(self.searched_tags)})
        return super().dispatch(request, *args, **kwargs)
