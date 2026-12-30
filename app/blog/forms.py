import re

from django import forms
from django.template.defaultfilters import striptags, truncatechars, truncatewords
from django.urls import reverse_lazy

from commons.templatetags.markup_markdown import blogpost_markdown
from helpers.regex import RE_HASHTAG, RE_URL

from .models import BlogPost


def clean_tags(tagstr):
    """
    Take a string and returns a list of unique tags,
    in lowercase. Raise a forms.ValidationError if there is
    one tag with less than 2 chars."""
    tags = list(dict.fromkeys(tagstr.lower().split()))
    for tag in tags:
        if len(tag) < 2:
            raise forms.ValidationError(f'Le tag "{tag}" est trop court, il doit au moins faire 2 caractères.')
        if not re.fullmatch(r"[\w\-]+", tag):
            raise forms.ValidationError(f'Le tag "{tag}" contient des caractères non-autorisés.')
    return tags


# Suggestions of tags, see autocomplete.js
TAGS_ATTRS = {"data-suggest-url": reverse_lazy("blog_api_tags"), "data-suggest-multiple": True}


class SearchByTagsForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tags"].widget.attrs.update(TAGS_ATTRS)

    def clean_tags(self):
        tags = clean_tags(self.cleaned_data["tags"])
        return " ".join(tags)

    class Meta:
        model = BlogPost
        fields = ["tags"]


class QuickShareForm(forms.Form):
    content = forms.CharField(
        label="Contenu du partage rapide",
        widget=forms.Textarea(
            attrs={
                "class": "quickshare-input markup-input markup-input-markdown",
                "rows": 2,
            }
        ),
    )

    def clean_content(self):
        data = self.cleaned_data["content"]

        # Content must have at least one link
        if not re.search(RE_URL, data):
            raise forms.ValidationError("Le texte doit au moins contenir un lien.")

        # Remove newlines
        data = " ".join(data.splitlines())

        data_without_markup = striptags(blogpost_markdown(re.sub(RE_URL, "", data)))

        # Set title
        self.cleaned_data["title"] = truncatechars(
            truncatewords(data_without_markup, 8), BlogPost._meta.get_field("title").max_length - 3
        )

        # Set tags
        tags = " ".join(re.findall(RE_HASHTAG, data_without_markup) + ["quickshare"])
        self.cleaned_data["tags"] = clean_tags(tags)

        return data


class UserCreatePostForm(forms.ModelForm):
    ACTION_DELETE = -1
    ACTION_DRAFT = BlogPost.STATUS_DRAFT
    ACTION_SUBMIT = BlogPost.STATUS_SUBMITTED
    ACTION_APPROVE = BlogPost.STATUS_APPROVED
    ACTION_PUBLISH = BlogPost.STATUS_PUBLISHED

    ACTION_CHOICES = (
        (ACTION_DELETE, "Supprimer"),
        (ACTION_DRAFT, "Enregistrer dans mes brouillons"),
        (ACTION_SUBMIT, "Soumettre aux modérateurs"),
        (ACTION_APPROVE, "Valider pour publication"),
        (ACTION_PUBLISH, "Publier directement"),
    )

    priority = forms.TypedChoiceField(
        coerce=int, choices=BlogPost.PRIORITY_CHOICES, label="Priorité", initial=BlogPost.PRIORITY_NORMAL, required=True
    )
    action = forms.TypedChoiceField(
        coerce=int, choices=ACTION_CHOICES[1:3], label="Action", initial=ACTION_DRAFT, required=True
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tags"].widget.attrs.update(TAGS_ATTRS)
        self.fields["abstract"].widget.attrs.update({"rows": 2, "class": "markup-input markup-input-markdown"})
        self.fields["text"].widget.attrs.update({"class": "markup-input markup-input-markdown"})

    def clean_tags(self):
        tags = clean_tags(self.cleaned_data["tags"])
        return " ".join(tags)

    class Meta:
        model = BlogPost
        fields = ["title", "tags", "abstract", "text", "priority"]


class StaffCreatePostForm(UserCreatePostForm):
    action = forms.TypedChoiceField(
        coerce=int,
        choices=UserCreatePostForm.ACTION_CHOICES[1:],
        label="Action",
        initial=UserCreatePostForm.ACTION_DRAFT,
        required=True,
    )

    class Meta:
        model = BlogPost
        fields = UserCreatePostForm.Meta.fields + ["action"]


class UserEditPostForm(UserCreatePostForm):
    action = forms.TypedChoiceField(
        coerce=int,
        choices=UserCreatePostForm.ACTION_CHOICES[:3],
        label="Action",
        initial=UserCreatePostForm.ACTION_DRAFT,
        required=True,
    )

    class Meta:
        model = BlogPost
        fields = UserCreatePostForm.Meta.fields + ["action"]


class StaffEditPostForm(UserEditPostForm):
    action = forms.TypedChoiceField(
        coerce=int,
        choices=UserCreatePostForm.ACTION_CHOICES,
        label="Action",
        initial=UserCreatePostForm.ACTION_APPROVE,
        required=True,
    )
