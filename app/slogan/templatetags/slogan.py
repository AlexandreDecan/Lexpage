from django import template

from ..models import Slogan

register = template.Library()


@register.simple_tag
def random_slogan():
    return Slogan.visible.get_random()
