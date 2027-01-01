from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import redirect
from django.views.generic import ListView
from django.views.generic.edit import CreateView

from .forms import SloganAddForm
from .models import Slogan


class SloganListView(ListView):
    queryset = Slogan.visible.all()
    template_name = "slogan/list.html"
    context_object_name = "slogan_list"
    paginate_by = 30
    paginate_orphans = 6

    def get_context_data(self, **kwargs):
        kwargs["form"] = SloganAddForm()
        return super().get_context_data(**kwargs)


class SloganRandomView(ListView):
    """
    Display as many random slogans as on a page of the list.
    """

    queryset = Slogan.visible.order_by("?")[: SloganListView.paginate_by]
    template_name = "slogan/random.html"
    context_object_name = "slogan_list"


class SloganAddView(LoginRequiredMixin, CreateView):
    form_class = SloganAddForm
    template_name = "slogan/list.html"

    def form_valid(self, form):
        user = self.request.user

        author = user.username
        slogan = form.cleaned_data["slogan"]
        obj_slogan = Slogan(author=author, slogan=slogan, is_visible=False)
        obj_slogan.save()

        messages.success(self.request, "Votre slogan a été enregistré. Il sera visible en ligne prochainement.")

        return redirect("slogan_list")

    def form_invalid(self, form):
        messages.error(self.request, "Le formulaire n'a pas été complété correctement.")
        return redirect("slogan_list")
