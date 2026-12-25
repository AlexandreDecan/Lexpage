from profile.models import ActiveUser

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import cached_property
from django.utils.html import format_html
from django.views.generic import ListView, View
from django.views.generic.edit import FormView
from notifications.models import Notification

from .forms import NewThreadForm, ReplyForm
from .models import Message, MessageBox, Thread


class ReplyView(LoginRequiredMixin, FormView):
    """
    Handle form submission for a reply in an existing thread.
    """

    template_name = None
    form_class = ReplyForm
    success_url = None

    def form_valid(self, form):
        box = get_object_or_404(MessageBox, thread=self.kwargs["thread"], user=self.request.user)
        box.thread.post_message(self.request.user, form.cleaned_data["text"])

        thread = box.thread
        recipients = thread.recipients
        recipients.remove(self.request.user)
        for recipient in recipients:
            Notification.objects.get_or_create(
                recipient=recipient,
                title="Nouveau message",
                description=format_html(
                    "{} a posté un nouveau message dans la conversation <em>{}</em>.",
                    self.request.user.get_username(),
                    thread.title,
                ),
                action=reverse("messaging_show", kwargs={"thread": thread.pk}) + "#unread",
                app="messaging",
                key=f"thread-{thread.pk}",
            )

        messages.success(self.request, "Message enregistré.")
        return redirect(reverse("messaging_show", kwargs={"thread": self.kwargs["thread"]}) + "#last")

    def form_invalid(self, form):
        messages.error(self.request, "\n".join(form["text"].errors))
        return redirect("messaging_show", thread=self.kwargs["thread"])


class MarkThreadView(LoginRequiredMixin, View):
    """
    Mark thread as archived, unarchived, starred, unstarred, read, unread, or deleted and redirect
    according to a `next` parameter if it exists.
    """

    def post(self, request, *args, **kwargs):
        thread = kwargs["thread"]
        next_page = request.GET.get("next")
        mark = kwargs["mark"]

        if mark not in ("archived", "unarchived", "starred", "unstarred", "read", "unread", "deleted"):
            return redirect("messaging_show", thread=thread)

        box = get_object_or_404(MessageBox, thread=thread, user=request.user)

        if mark == "archived":
            messages.success(request, "La discussion a été déplacée vers les archives.")
            box.mark_archived()
        elif mark == "unarchived":
            messages.success(request, "La discussion a été déplacée vers la boîte de réception.")
            box.mark_normal()
        elif mark == "starred":
            messages.success(request, "Une étoile a été ajoutée à la discussion.")
            box.mark_starred()
        elif mark == "unstarred":
            messages.success(request, "Une étoile a été retirée de la discussion.")
            box.mark_unstarred()
        elif mark == "read":
            messages.success(request, "La discussion a été marquée comme lue.")
            box.mark_read()
        elif mark == "unread":
            messages.success(request, "La discussion a été marquée comme non-lue.")
            box.mark_unread()
        elif mark == "deleted":
            messages.success(request, "La discussion a été supprimée.")
            box.mark_deleted()
            if next_page == "thread":
                next_page = None

        if next_page == "archived":
            return redirect("messaging_archived")
        if next_page == "thread":
            return redirect("messaging_show", thread=thread)
        return redirect("messaging_inbox")


class NewThreadView(LoginRequiredMixin, FormView):
    """
    Display and handle the form needed to create a new thread.
    If a `username` is specified, then this username is used as a default recipient.
    """

    template_name = "messaging/thread_new.html"
    form_class = NewThreadForm
    success_url = None  # Is set according to the new created thread

    def get_initial(self):
        initial = super().get_initial()
        if "username" in self.kwargs:
            initial["recipients"] = get_object_or_404(ActiveUser, username=self.kwargs["username"])
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        data = form.cleaned_data
        # Remove user from recipients, if needed
        targets = [recipient for recipient in data["recipients"] if recipient != self.request.user]
        new_box = Thread.objects.create_thread(self.request.user, data["title"], data["text"], targets)

        thread = new_box.thread
        recipients = thread.recipients
        recipients.remove(self.request.user)

        for recipient in recipients:
            Notification.objects.get_or_create(
                recipient=recipient,
                title="Nouvelle conversation",
                description=format_html(
                    "{} a entamé une nouvelle conversation avec vous : <em>{}</em>.",
                    self.request.user.get_username(),
                    thread.title,
                ),
                action=reverse("messaging_show", kwargs={"thread": thread.pk}),
                app="messaging",
                key=f"thread-{thread.pk}",
            )

        messages.success(self.request, "La nouvelle conversation a été enregistrée.")
        return redirect("messaging_show", thread=thread.pk)


class MessageListView(LoginRequiredMixin, ListView):
    """
    Display the content of a given thread.
    """

    template_name = "messaging/thread_show.html"
    context_object_name = "message_list"

    @cached_property
    def box(self):
        return get_object_or_404(MessageBox, thread=self.kwargs["thread"], user=self.request.user)

    def get_queryset(self):
        return Message.objects.filter(thread=self.box.thread)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["user_list"] = self.box.thread.recipients
        # Read before mark_read(), which replaces it
        context["date_read"] = self.box.date_read
        context["box"] = self.box
        context["form"] = ReplyForm()

        self.box.mark_read()
        return context


class ThreadListView(LoginRequiredMixin, ListView):
    """
    Display the content of the given message box (chosen from `filter` url parameter).
    """

    template_name = "messaging/thread_list.html"
    context_object_name = "box_list"

    def get_queryset(self):
        boxes = MessageBox.objects.filter(user=self.request.user)
        if self.kwargs.get("filter") == "archived":
            boxes = boxes.archived()
        else:
            boxes = boxes.unarchived()
        return boxes.order_by("-thread__last_message__date")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        for box in context["box_list"]:
            box.correspondents = [user for user in box.thread.recipients if user != self.request.user]

        # Set '?next=' if needed
        if self.kwargs.get("filter") == "archived":
            context["archived"] = True
            context["next"] = "?next=archived"

        return context
