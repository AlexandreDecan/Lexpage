from helpers.views import MonthlyArchiveView

from .models import Message


class MessageListView(MonthlyArchiveView):
    """
    Display all the messages by month.
    """

    queryset = Message.objects.all().reverse()
    date_field = "date"
    template_name = "minichat/list.html"
    context_object_name = "message_list"
