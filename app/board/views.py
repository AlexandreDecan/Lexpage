from blog.models import BlogPost
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.template.defaultfilters import force_escape
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.views.generic import ListView
from django.views.generic.base import RedirectView
from django.views.generic.edit import FormView
from notifications.models import Notification

from .forms import MessageForm, MessageModerateForm, ThreadForm
from .models import BlogBoardLink, Flag, Message, MessageHistory, Thread

MESSAGES_PER_THREADPAGE = 10
THREADS_PER_PAGE = 20
MESSAGES_PER_PAGE = 50  # archives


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
        self.thread = get_object_or_404(Thread.objects, pk=self.kwargs["thread"])
        return Message.objects.all().filter(thread=self.thread)

    def get_context_data(self, **kwargs):
        context = ListView.get_context_data(self, **kwargs)
        # Context also contains is_paginated, paginator, page_obj

        self.thread.annotate_flag(self.request.user)
        context["thread"] = self.thread

        # Do we need to display the last message of the previous page?
        if context["page_obj"].has_previous:
            previous_message = context["message_list"][0].previous_message()
            context["previous"] = previous_message

        # Update flag if needed
        last_index = len(context["message_list"]) - 1
        Flag.objects.read(self.request.user, context["message_list"][last_index])

        # Display form if needed
        if self.request.user.is_authenticated:
            context["form"] = MessageForm()

        return context


class ThreadUnreadRedirectView(RedirectView):
    """
    Redirect to the first unread message in the given thread.
    """

    permanent = False

    dispatch = method_decorator(login_required)(RedirectView.dispatch)

    def get_redirect_url(self, **kwargs):
        # Last read message
        message = get_object_or_404(Flag.objects, thread=kwargs["thread"], user=self.request.user).message
        position = message.position()

        # If the last read is the last message (ie. "doubleclick" on flag)
        if message == message.thread.last_message:
            pass
        else:
            # First new message is at position + 1
            position += 1

        page = (position // MESSAGES_PER_THREADPAGE) + 1
        anchor = "#new"

        return (
            reverse("board_thread_show", kwargs={"thread": kwargs["thread"], "slug": message.thread.slug, "page": page})
            + anchor
        )


class ThreadReplyView(FormView):
    """
    Form and logical handling for a reply in the given thread.
    """

    template_name = "board/thread_reply.html"
    form_class = MessageForm
    success_url = None

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        self.thread = get_object_or_404(Thread.objects, pk=self.kwargs["thread"])
        return FormView.dispatch(self, request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = FormView.get_context_data(self, **kwargs)
        context["thread"] = self.thread
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        message = Message(author=self.request.user, thread=self.thread, text=data["text"])
        message.save()
        report_mentions(self.request, message.parse_anchors())

        return FormView.form_valid(self, form)

    def get_success_url(self):
        return (
            reverse_lazy("board_thread_show_last", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})
            + "#last"
        )


class ThreadMarkUnreadView(RedirectView):
    """
    Mark the given thread unread and redirect.
    """

    permanent = False

    dispatch = method_decorator(login_required)(RedirectView.dispatch)

    def get_redirect_url(self, **kwargs):
        thread = get_object_or_404(Thread.objects, pk=kwargs["thread"])
        # Remove flag if any
        try:
            flag = Flag.objects.all().get(thread=thread.pk, user=self.request.user)
            flag.delete()
        except Flag.DoesNotExist:
            pass
        messages.success(self.request, "La discussion a été marquée comme non-lue.")
        return reverse_lazy("board_latests")


class ThreadDeleteView(RedirectView):
    """
    Delete the given thread and redirect.
    """

    permanent = False

    dispatch = method_decorator(login_required)(RedirectView.dispatch)

    def get_redirect_url(self, **kwargs):
        thread = get_object_or_404(Thread.objects, pk=kwargs["thread"])
        if self.request.user.has_perm("board.can_destroy"):
            thread.delete()
            messages.success(self.request, "La discussion a été supprimée.")
            return reverse_lazy("board_latests")
        else:
            raise Http404


class ThreadCreateView(FormView):
    """
    Create a new thread and display its content on form submission.
    """

    template_name = "board/thread_create.html"
    form_class = ThreadForm
    success_url = None

    dispatch = method_decorator(login_required)(FormView.dispatch)

    def form_valid(self, form):
        data = form.cleaned_data

        thread = Thread(title=data["title"])
        thread.save()

        message = Message(author=self.request.user, thread=thread, text=data["text"])
        message.save()
        report_mentions(self.request, message.parse_anchors())

        self.thread = thread  # For success url

        return FormView.form_valid(self, form)

    def get_success_url(self):
        return reverse_lazy("board_thread_show_last", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})


class ThreadCreateForPostView(FormView):
    """
    Create a new thread and display its content on form submission.
    This view must be used when the newly created thread is linked with a
    post from the blog application.
    """

    template_name = "board/thread_create_for_post.html"
    form_class = ThreadForm
    success_url = None

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        self.blogpost = get_object_or_404(BlogPost.published, pk=self.kwargs["post"])
        return FormView.dispatch(self, request, *args, **kwargs)

    def get_initial(self):
        title = f"Billet - {self.blogpost.title}"
        max_length = Thread._meta.get_field("title").max_length

        if len(title) > max_length:
            title = title[: max_length - 3].rsplit(" ", 1)[0] + "..."

        return {
            "title": title,
        }

    def get_context_data(self, **kwargs):
        context = FormView.get_context_data(self, **kwargs)
        context["post"] = self.blogpost
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        # Create thread
        thread = Thread(title=data["title"])
        thread.save()

        # Post message
        message = Message(author=self.request.user, thread=thread, text=data["text"])
        message.save()
        report_mentions(self.request, message.parse_anchors())

        # Create link with blogpost
        link = BlogBoardLink(thread=thread, post=self.blogpost)
        link.save()

        # We'll need this in get_succes_url()
        self.thread = thread

        return FormView.form_valid(self, form)

    def get_success_url(self):
        return reverse_lazy("board_thread_show_last", kwargs={"thread": self.thread.pk, "slug": self.thread.slug})


class MessageRedirectView(RedirectView):
    """
    Given a Message id, redirect to the related page on the related thread.
    """

    permanent = False

    def get_redirect_url(self, **kwargs):
        message = get_object_or_404(Message.objects, pk=kwargs["message"])
        position = message.position()
        page = (position // MESSAGES_PER_THREADPAGE) + 1
        return (
            reverse(
                "board_thread_show", kwargs={"thread": message.thread.pk, "slug": message.thread.slug, "page": page}
            )
            + "#msg"
            + str(message.pk)
        )


class MessageEditView(FormView):
    """
    View that allow the edition of a message.
    Can be used by every user that is the message's author and if the message
    is not already moderated, or by any user that has board.can_moderate permission.
    """

    template_name = "board/message_edit.html"
    form_class = MessageForm
    success_url = None

    @method_decorator(login_required)
    def dispatch(self, request, *args, **kwargs):
        # Message is saved as an instance attribute because we need it
        # in get_initial and in form_valid and in get_context_data.
        self.message = get_object_or_404(Message.objects, pk=self.kwargs["message"])

        can_we = ((self.message.author == self.request.user) and not self.message.moderated) or (
            self.request.user.has_perm("board.can_moderate")
        )
        if not can_we:
            raise Http404
        return FormView.dispatch(self, request, *args, **kwargs)

    def get_form(self, form_class=None):
        if self.request.user.has_perm("board.can_moderate"):
            form_class = MessageModerateForm
        else:
            form_class = MessageForm
        return FormView.get_form(self, form_class)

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
                    description=f"L'un de vos messages a été modéré par {self.request.user.get_username()} dans "
                    f"la discussion <em>{force_escape(self.message.thread.title)}</em>.",
                    action=reverse("board_message_show", kwargs={"message": self.message.pk}),
                    app="board",
                    key=f"thread-{self.message.thread.pk}",
                )

                messages.warning(self.request, "Le message a été modéré.")
            else:
                self.message.moderated = False
            self.message.save()
        messages.success(self.request, "Le message a été modifié.")
        return FormView.form_valid(self, form)

    def get_context_data(self, **kwargs):
        context = FormView.get_context_data(self, **kwargs)
        context["message"] = self.message

        # Message history
        context["history_list"] = MessageHistory.objects.all().filter(message=self.message).order_by("-date")
        return context

    def get_success_url(self):
        return reverse_lazy("board_message_show", kwargs={"message": self.message.pk})


class MessageDeleteView(RedirectView):
    """
    Delete given message and redirect to the thread.
    """

    permanent = False

    dispatch = method_decorator(login_required)(RedirectView.dispatch)

    def get_redirect_url(self, **kwargs):
        message = get_object_or_404(Message.objects, pk=kwargs["message"])

        if self.request.user.has_perm("board.can_destroy") or (
            self.request.user == message.author and message.is_time_to_delete()
        ):
            previous = message.previous_message()
            anchor = previous if previous else message.next_message()
            message.delete()

            messages.success(self.request, "Le message a été supprimé.")
            if anchor:
                return reverse_lazy("board_message_show", kwargs={"message": anchor.pk})
            else:
                messages.success(self.request, "La discussion étant vide, elle a été supprimée également.")
                return reverse_lazy("board_latests")
        else:
            if not self.request.user.has_perm("board.can_destroy"):
                # User is not an admin, display a nicer message than 404.
                messages.error(
                    self.request,
                    "Vous ne disposez que de 5 minutes pour supprimer ce message, et elles "
                    + "sont malheureusement écoulées.",
                )
                return reverse_lazy("board_message_show", kwargs={"message": message.pk})
            else:
                raise Http404


class MessageMarkUnreadView(RedirectView):
    """
    Mark given message as unread and redirect to thread list.
    """

    permanent = False

    dispatch = method_decorator(login_required)(RedirectView.dispatch)

    def get_redirect_url(self, **kwargs):
        message = get_object_or_404(Message.objects, pk=kwargs["message"])
        Flag.objects.unread(self.request.user, message)
        messages.success(self.request, "Le nouveau marqueur de lecture a été enregistré.")
        return reverse_lazy("board_latests")


class BoardLatestsView(ListView):
    """
    List of threads ordered by last message date.
    """

    template_name = "board/latests.html"
    context_object_name = "thread_list"
    allow_empty = False
    queryset = Thread.objects.all().order_by("-last_message__date")
    paginate_by = THREADS_PER_PAGE
    paginate_orphans = THREADS_PER_PAGE // 5

    def paginate_queryset(self, queryset, page_size):
        (paginator, page, object_list, is_paginated) = ListView.paginate_queryset(self, queryset, page_size)
        for thread in object_list:
            thread.annotate_flag(self.request.user)
        return paginator, page, object_list, is_paginated


class BoardArchivesView(ListView):
    """
    List of threads ordered by first message date.
    """

    template_name = "board/archives.html"
    context_object_name = "thread_list"
    allow_empty = False
    queryset = Thread.objects.all()
    paginate_by = THREADS_PER_PAGE
    paginate_orphans = THREADS_PER_PAGE // 5

    def paginate_queryset(self, queryset, page_size):
        (paginator, page, object_list, is_paginated) = ListView.paginate_queryset(self, queryset, page_size)
        for thread in object_list:
            thread.annotate_flag(self.request.user)
        return paginator, page, object_list, is_paginated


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


class FollowedView(ListView):
    """
    List of followed threads. A thread is followed by a user if this user
    has a flag on the thread (either read or unread). If filter_unread is
    set, then only the threads with an unread flag are returned.
    """

    template_name = "board/followed.html"
    context_object_name = "thread_list"
    allow_empty = True
    paginate_by = THREADS_PER_PAGE
    paginate_orphans = THREADS_PER_PAGE // 5

    @method_decorator(login_required)
    def dispatch(self, *args, **kwargs):
        if "filter_unread" in kwargs:
            self.filter_unread = kwargs["filter_unread"]
        else:
            self.filter_unread = False
        return ListView.dispatch(self, *args, **kwargs)

    def get_queryset(self):
        queryset = Flag.objects.all().filter(user=self.request.user)
        if self.filter_unread:
            queryset = queryset.exclude(message=F("thread__last_message"))
        return queryset.order_by("thread__date_created")

    def get_context_data(self, **kwargs):
        context = ListView.get_context_data(self, **kwargs)
        context["filter_unread"] = self.filter_unread
        return context

    def paginate_queryset(self, queryset, page_size):
        (paginator, page, object_list, is_paginated) = ListView.paginate_queryset(self, queryset, page_size)
        object_list = [x.thread for x in object_list]
        for thread in object_list:
            thread.annotate_flag(self.request.user)
        return (paginator, page, object_list, is_paginated)
