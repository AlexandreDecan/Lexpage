from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView


class MarkupPreviewView(LoginRequiredMixin, TemplateView):
    template_name = "commons/markup_preview.html"

    def post(self, request, *args, **kwargs):
        context = self.get_context_data(**kwargs)

        context["markup"] = kwargs["markup"]
        try:
            context["content"] = self.request.POST["content"]
        except KeyError:
            pass
        return self.render_to_response(context)
