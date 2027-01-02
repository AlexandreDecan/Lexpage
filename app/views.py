from django.core.paginator import Paginator
from django.shortcuts import render

from blog.models import BlogPost
from board.models import Thread
from board.views import BoardLatestsView
from minichat.models import Message

HOMEPAGE_POST_NUMBER = 8  # Maximum number of posts to display


def homepage(request):
    """
    Simple view corresponding to the homepage. It provides some blog posts
    and some board posts, including annotated threads).
    """
    context = {}

    # Latest posts
    context["post_list"] = BlogPost.objects.published().order_by("-date_published")[:HOMEPAGE_POST_NUMBER]

    # Latest threads
    threads_paginator = Paginator(
        object_list=Thread.objects.order_by("-last_message__date"),
        per_page=BoardLatestsView.paginate_by,
        orphans=BoardLatestsView.paginate_orphans,
        allow_empty_first_page=True,
    )
    threads = threads_paginator.page(1)
    for thread in threads.object_list:
        thread.annotate_flag(request.user)

    context["threads"] = threads

    # Is the last message of the minichat a new one? By pk, as the date has no index.
    if request.user.is_authenticated and request.user.profile.last_visit:
        message = Message.objects.order_by("-pk").first()
        context["new_minichat_message"] = (
            message and message.user_id != request.user.pk and message.date > request.user.profile.last_visit
        )

    return render(request, "homepage.html", context)
