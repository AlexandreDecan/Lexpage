from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.paginator import EmptyPage, Paginator
from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.utils.html import format_html
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import ListView
from django.views.generic.base import RedirectView
from django.views.generic.edit import FormView

from blog.models import BlogPost
from notifications.models import Notification

from .forms import MessageForm, MessageModerateForm, ThreadForm
from .models import BlogBoardLink, Flag, Message, MessageHistory, Thread
from .signals import moderation_notification_key

MESSAGES_PER_THREADPAGE = 10
THREADS_PER_PAGE = 20
MESSAGES_PER_PAGE = 50  # archives
MISSED_MESSAGES_SESSION_KEY = "board_missed_messages"


def report_mentions(request, users):
    """
    Tell the current user which users were notified because they were mentioned in his message.
    """
    usernames = sorted((user.get_username() for user in users), key=str.lower)
    if not usernames:
        return
    if len(usernames) == 1:
        recipients = usernames[0]
    else:
        recipients = ", ".join(usernames[:-1]) + " et " + usernames[-1]
    messages.info(request, f"Une notification a été envoyée à {recipients}.")


def create_thread(request, title, text):
    """
    Create a thread with its first message, and tell the author which users were mentioned.
    """
    thread = Thread.objects.create(title=title)
    message = Message.objects.create(author=request.user, thread=thread, text=text)
    report_mentions(request, message.parse_anchors())
    return thread


def thread_list_url(request):
    """
    URL of the list of threads from which an action was submitted (`next`), or of the latest threads.
    """
    url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return url
    return reverse("board_latests")


class ThreadPaginator(Paginator):
    """
    Return the last page instead of a page that is beyond it: this page may no longer exist after an action on
    one of its threads.
    """

    def validate_number(self, number):
        try:
            return super().validate_number(number)
        except EmptyPage:
            if int(number) > self.num_pages:
                return self.num_pages
            raise


class AnnotateFlagMixin:
    """
    Annotate the threads of the current page with the flag of the current user.
    """

    def paginate_queryset(self, queryset, page_size):
        paginator, page, object_list, is_paginated = super().paginate_queryset(queryset, page_size)
        for thread in object_list:
            thread.annotate_flag(self.request.user)
        return paginator, page, object_list, is_paginated


# Provide form
class ThreadView(ListView):
    """
    List of threads.
    """

    template_name = "board/thread_show.html"
    context_object_name = "message_list"
    allow_empty = False
    queryset = None
    paginate_by = MESSAGES_PER_THREADPAGE

    def get_queryset(self):
        self.thread = get_object_or_404(Thread, pk=self.kwargs["thread"])
        return Message.objects.filter(thread=self.thread)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Context also contains is_paginated, paginator, page_obj

        self.thread.annotate_flag(self.request.user)
        context["thread"] = self.thread

        # Do we need to display the last message of the previous page?
        if context["page_obj"].has_previous():
            context["previous"] = context["message_list"][0].previous_message()

        # Update flag if needed
        last_index = len(context["message_list"]) - 1
        Flag.objects.read(self.request.user, context["message_list"][last_index])

        # Display form if needed
        if self.request.user.is_authenticated:
            context["form"] = MessageForm()

        # Warn, next to the message just posted, about the messages posted in between
        missed = self.request.session.pop(MISSED_MESSAGES_SESSION_KEY, None)
        if missed and any(message.pk == missed["message"] for message in context["message_list"]):
            context["missed"] = missed

        return context


class ThreadUnreadRedirectView(LoginRequiredMixin, RedirectView):
    """
    Redirect to the first unread message in the given thread.
    """

    permanent = False

    def get_redirect_url(self, **kwargs):
        # Last read message
        message = get_object_or_404(Flag, thread=kwargs["thread"], user=self.request.user).message
        position = message.position()

        # First new message is at position + 1, unless the last read is the last message (ie. "doubleclick" on flag)
        if message != message.thread.last_message:
            position += 1

        page = (position // MESSAGES_PER_THREADPAGE) + 1
        anchor = "#new"

        return (
            reverse("board_thread_show", kwargs={"thread": kwargs["thread"], "slug": message.thread.slug, "page": page})
            + anchor
        )


class ThreadReplyView(LoginRequiredMixin, FormView):
    """
    Form and logical handling for a reply in the given thread.
    """

    template_name = "board/thread_reply.html"
    form_class = MessageForm
    success_url = None

    @cached_property
    def thread(self):
        return get_object_or_404(Thread, pk=self.kwargs["thread"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["thread"] = self.thread
        return context

    def unread_messages(self):
        """
        Messages of the thread that the current user has not read yet, according to their flag.
        Without a flag, we cannot tell what was read, so no message is considered.
        """
        flag = Flag.objects.filter(user=self.request.user, thread=self.thread).select_related("message").first()
        if flag is None:
            return Message.objects.none()
        return Message.objects.filter(thread=self.thread, date__gt=flag.message.date)

    def form_valid(self, form):
        unread = self.unread_messages()
        count = unread.count()
        first_unread = unread.first() if count else None

        data = form.cleaned_data
        message = Message(author=self.request.user, thread=self.thread, text=data["text"])
        message.save()
        report_mentions(self.request, message.parse_anchors())

        if count:
            self.request.session[MISSED_MESSAGES_SESSION_KEY] = {
                "message": message.pk,
                "first": first_unread.pk,
                "count": count,
            }
            if count == 1:
                text = "Un message que vous n'aviez pas lu a été posté avant le vôtre."
            else:
                text = f"{count} messages que vous n'aviez pas lus ont été postés avant le vôtre."
            messages.warning(self.request, text)

        return super().form_valid(form)

    def get_success_url(self):
        return (
            reverse_lazy("board_thread_show_last", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})
            + "#last"
        )


class ThreadMarkReadView(LoginRequiredMixin, RedirectView):
    """
    Mark the given thread read and redirect.
    """

    permanent = False
    http_method_names = ("post", "options")

    def get_redirect_url(self, **kwargs):
        thread = get_object_or_404(Thread, pk=kwargs["thread"])
        Flag.objects.read(self.request.user, thread.last_message)
        messages.success(self.request, "La discussion a été marquée comme lue.")
        return thread_list_url(self.request)


class ThreadMarkUnreadView(LoginRequiredMixin, RedirectView):
    """
    Mark the given thread unread and redirect.
    """

    permanent = False
    http_method_names = ("post", "options")

    def get_redirect_url(self, **kwargs):
        thread = get_object_or_404(Thread, pk=kwargs["thread"])
        # Remove flag if any
        Flag.objects.filter(thread=thread, user=self.request.user).delete()
        messages.success(self.request, "La discussion a été marquée comme non-lue.")
        return thread_list_url(self.request)


class ThreadDeleteView(LoginRequiredMixin, RedirectView):
    """
    Delete the given thread and redirect.
    """

    permanent = False
    http_method_names = ("post", "options")

    def get_redirect_url(self, **kwargs):
        thread = get_object_or_404(Thread, pk=kwargs["thread"])
        if self.request.user.has_perm("board.can_destroy"):
            thread.delete()
            messages.success(self.request, "La discussion a été supprimée.")
            return thread_list_url(self.request)
        raise Http404


class ThreadCreateView(LoginRequiredMixin, FormView):
    """
    Create a new thread and display its content on form submission.
    """

    template_name = "board/thread_create.html"
    form_class = ThreadForm
    success_url = None

    def form_valid(self, form):
        self.thread = create_thread(self.request, form.cleaned_data["title"], form.cleaned_data["text"])
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("board_thread_show_last", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})


class ThreadCreateForPostView(LoginRequiredMixin, FormView):
    """
    Create a new thread and display its content on form submission.
    This view must be used when the newly created thread is linked with a
    post from the blog application.
    """

    template_name = "board/thread_create_for_post.html"
    form_class = ThreadForm
    success_url = None

    @cached_property
    def blogpost(self):
        return get_object_or_404(BlogPost.objects.published(), pk=self.kwargs["post"])

    def get_initial(self):
        title = f"Billet - {self.blogpost.title}"
        max_length = Thread._meta.get_field("title").max_length

        if len(title) > max_length:
            title = title[: max_length - 3].rsplit(" ", 1)[0] + "..."

        return {
            "title": title,
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["post"] = self.blogpost
        return context

    def form_valid(self, form):
        self.thread = create_thread(self.request, form.cleaned_data["title"], form.cleaned_data["text"])
        BlogBoardLink.objects.create(thread=self.thread, post=self.blogpost)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("board_thread_show_last", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})


class MessageRedirectView(RedirectView):
    """
    Given a Message id, redirect to the related page on the related thread.
    """

    permanent = False

    def get_redirect_url(self, **kwargs):
        message = get_object_or_404(Message, pk=kwargs["message"])
        position = message.position()
        page = (position // MESSAGES_PER_THREADPAGE) + 1
        return (
            reverse(
                "board_thread_show", kwargs={"thread": message.thread.pk, "slug": message.thread.slug, "page": page}
            )
            + "#msg"
            + str(message.pk)
        )


class MessageEditView(UserPassesTestMixin, FormView):
    """
    View that allow the edition of a message.
    Can be used by every user that is the message's author and if the message
    is not already moderated, or by any user that has board.can_moderate permission.
    """

    template_name = "board/message_edit.html"
    form_class = MessageForm
    success_url = None

    @cached_property
    def message(self):
        return get_object_or_404(Message, pk=self.kwargs["message"])

    def test_func(self):
        user = self.request.user
        if not user.is_authenticated:
            return False
        return (self.message.author == user and not self.message.moderated) or user.has_perm("board.can_moderate")

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            # Raise 404 rather than 403, do not expose that this message exists
            raise Http404
        return super().handle_no_permission()

    def get_form_class(self):
        return MessageModerateForm if self.request.user.has_perm("board.can_moderate") else MessageForm

    def get_initial(self):
        return {"text": self.message.text, "moderated": self.message.moderated}

    def form_valid(self, form):
        data = form.cleaned_data
        old_recipients = self.message.parse_anchors()
        self.message.modify(self.request.user, data["text"])
        report_mentions(self.request, self.message.parse_anchors() - old_recipients)
        if self.request.user.has_perm("board.can_moderate") and ("moderated" in data):
            if data["moderated"]:
                self.message.moderated = True

                Notification.objects.get_or_create(
                    recipient=self.message.author,
                    title="Message modéré",
                    description=format_html(
                        "L'un de vos messages a été modéré par {} dans la discussion <em>{}</em>.",
                        self.request.user.get_username(),
                        self.message.thread.title,
                    ),
                    action=self.message.get_absolute_url(),
                    app="board",
                    key=moderation_notification_key(self.message),
                )

                messages.warning(self.request, "Le message a été modéré.")
            else:
                self.message.moderated = False
            self.message.save()
        messages.success(self.request, "Le message a été modifié.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["message"] = self.message

        # Message history
        context["history_list"] = MessageHistory.objects.filter(message=self.message).order_by("-date")
        return context

    def get_success_url(self):
        return reverse_lazy("board_message_show", kwargs={"message": self.message.pk})


class MessageDeleteView(LoginRequiredMixin, RedirectView):
    """
    Delete given message and redirect to the thread.
    """

    permanent = False
    http_method_names = ("post", "options")

    def get_redirect_url(self, **kwargs):
        message = get_object_or_404(Message, pk=kwargs["message"])

        if self.request.user.has_perm("board.can_destroy") or (
            self.request.user == message.author and message.is_time_to_delete()
        ):
            anchor = message.previous_message() or message.next_message()
            message.delete()

            messages.success(self.request, "Le message a été supprimé.")
            if anchor:
                return reverse_lazy("board_message_show", kwargs={"message": anchor.pk})
            messages.success(self.request, "La discussion étant vide, elle a été supprimée également.")
            return reverse_lazy("board_latests")
        # User is not an admin, display a nicer message than 404.
        messages.error(
            self.request,
            "Vous ne disposez que de 5 minutes pour supprimer ce message, et elles sont malheureusement écoulées.",
        )
        return reverse_lazy("board_message_show", kwargs={"message": message.pk})


class MessageMarkUnreadView(LoginRequiredMixin, RedirectView):
    """
    Mark given message as unread and redirect to thread list.
    """

    permanent = False
    http_method_names = ("post", "options")

    def get_redirect_url(self, **kwargs):
        message = get_object_or_404(Message, pk=kwargs["message"])
        Flag.objects.unread(self.request.user, message)
        messages.success(self.request, "Le nouveau marqueur de lecture a été enregistré.")
        return reverse_lazy("board_latests")


class BoardLatestsView(AnnotateFlagMixin, ListView):
    """
    List of threads ordered by last message date.
    """

    template_name = "board/latests.html"
    context_object_name = "thread_list"
    allow_empty = False
    queryset = Thread.objects.order_by("-last_message__date")
    paginator_class = ThreadPaginator
    paginate_by = THREADS_PER_PAGE
    paginate_orphans = THREADS_PER_PAGE // 5


class BoardArchivesView(AnnotateFlagMixin, ListView):
    """
    List of threads ordered by first message date.
    """

    template_name = "board/archives.html"
    context_object_name = "thread_list"
    allow_empty = False
    queryset = Thread.objects.all()
    paginator_class = ThreadPaginator
    paginate_by = THREADS_PER_PAGE
    paginate_orphans = THREADS_PER_PAGE // 5


class BoardArchivesMessagesView(ListView):
    """
    Full list of messages.
    """

    template_name = "board/archives_messages.html"
    context_object_name = "message_list"
    allow_empty = False
    queryset = Message.objects.all()
    paginate_by = MESSAGES_PER_PAGE
    paginate_orphans = MESSAGES_PER_PAGE // 5


class FollowedView(LoginRequiredMixin, ListView):
    """
    List of followed threads. A thread is followed by a user if this user
    has a flag on the thread (either read or unread). If filter_unread is
    set, then only the threads with an unread flag are returned.
    """

    template_name = "board/followed.html"
    context_object_name = "thread_list"
    allow_empty = True
    paginator_class = ThreadPaginator
    paginate_by = THREADS_PER_PAGE
    paginate_orphans = THREADS_PER_PAGE // 5

    @property
    def filter_unread(self):
        return self.kwargs.get("filter_unread", False)

    def get_queryset(self):
        queryset = Flag.objects.filter(user=self.request.user)
        if self.filter_unread:
            queryset = queryset.exclude(message=F("thread__last_message"))
        return queryset.order_by("thread__date_created")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filter_unread"] = self.filter_unread
        return context

    def paginate_queryset(self, queryset, page_size):
        (paginator, page, object_list, is_paginated) = super().paginate_queryset(queryset, page_size)
        object_list = [x.thread for x in object_list]
        for thread in object_list:
            thread.annotate_flag(self.request.user)
        return (paginator, page, object_list, is_paginated)
