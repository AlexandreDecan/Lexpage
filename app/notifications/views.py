from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404
from django.views.generic import RedirectView

from .models import Notification


class ShowView(LoginRequiredMixin, RedirectView):
    permanent = False

    def get_redirect_url(self, **kwargs):
        notification = get_object_or_404(Notification.objects, pk=kwargs["pk"], recipient=self.request.user.pk)
        notification.dismiss()
        return notification.action
