from django import template
from django.contrib.flatpages.models import FlatPage
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag
def flatpageblock(url):
    """
    Provide the title, the url and the content of the flatpage whose
    url is given by 'url'.
    """
    try:
        flatpage = FlatPage.objects.get(url=url)
    except FlatPage.DoesNotExist:
        return None
    return {"title": mark_safe(flatpage.title), "url": flatpage.url, "content": mark_safe(flatpage.content)}
