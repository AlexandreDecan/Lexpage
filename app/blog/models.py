import math
import re
from collections import Counter
from datetime import timedelta

from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse
from django.utils.html import format_html
from django.utils.text import slugify
from django.utils.timezone import now

from helpers.regex import RE_BARE_URL
from notifications.models import Notification

POST_ICONS = {
    "achat": "fa-solid fa-cart-shopping",
    "actualité": "fa-solid fa-bolt",
    "argent": "fa-solid fa-money-bill-1",
    "amour": "fa-solid fa-heart",
    "android": "fa-solid fa-mobile-screen-button",
    "animaux": "fa-solid fa-paw",
    "animation": "fa-solid fa-film",
    "archive": "fa-solid fa-box-archive",
    "astuces": "fa-regular fa-lightbulb",
    "bd": "fa-regular fa-comment",
    "bière": "fa-solid fa-beer-mug-empty",
    "blague": "fa-regular fa-face-laugh-squint",
    "bouffe": "fa-solid fa-utensils",
    "cadeau": "fa-solid fa-gift",
    "calendrier": "fa-solid fa-calendar-days",
    "carte": "fa-regular fa-map",
    "casse-tête": "fa-solid fa-puzzle-piece",
    "citation": "fa-solid fa-quote-right",
    "clavier": "fa-regular fa-keyboard",
    "code": "fa-solid fa-code",
    "coeur": "fa-solid fa-heart",
    "court-métrage": "fa-solid fa-film",
    "date": "fa-solid fa-calendar-days",
    "download": "fa-solid fa-download",
    "économie": "fa-solid fa-money-bill-1",
    "énigme": "fa-solid fa-puzzle-piece",
    "femme": "fa-solid fa-person-dress",
    "film": "fa-solid fa-film",
    "geek": "fa-solid fa-microchip",
    "graphique": "fa-solid fa-chart-column",
    "homme": "fa-solid fa-person",
    "humour": "fa-regular fa-face-laugh-squint",
    "ios": "fa-solid fa-mobile-screen-button",
    "ipad": "fa-solid fa-tablet-screen-button",
    "iphone": "fa-solid fa-mobile-screen-button",
    "image": "fa-regular fa-image",
    "internet": "fa-solid fa-earth-europe",
    "jeu": "fa-solid fa-gamepad",
    "lecture": "fa-solid fa-book",
    "livre": "fa-solid fa-book",
    "maison": "fa-solid fa-house",
    "mobile": "fa-solid fa-mobile-screen-button",
    "monde": "fa-solid fa-earth-europe",
    "musique": "fa-solid fa-music",
    "nourriture": "fa-solid fa-utensils",
    "nsfw": "fa-solid fa-triangle-exclamation",
    "p2p": "fa-solid fa-right-left",
    "pc": "fa-solid fa-desktop",
    "people": "fa-solid fa-users",
    "photo": "fa-solid fa-camera",
    "quickshare": "fa-solid fa-share-nodes",
    "réseau": "fa-solid fa-signal",
    "sciences": "fa-solid fa-flask",
    "smartphone": "fa-solid fa-mobile-screen-button",
    "statistique": "fa-solid fa-chart-column",
    "tablette": "fa-solid fa-tablet-screen-button",
    "téléchargement": "fa-solid fa-download",
    "téléphone": "fa-solid fa-phone",
    "terre": "fa-solid fa-earth-europe",
    "vidéo": "fa-solid fa-video",
    "voyage": "fa-solid fa-plane",
    "wifi": "fa-solid fa-signal",
}


class BlogPostQuerySet(models.QuerySet):
    def drafts(self):
        return self.filter(status=BlogPost.STATUS_DRAFT).order_by("-date_created")

    def submitted(self):
        return self.filter(status=BlogPost.STATUS_SUBMITTED).by_priority()

    def approved(self):
        return self.filter(status=BlogPost.STATUS_APPROVED).by_priority()

    def published(self):
        return self.filter(status=BlogPost.STATUS_PUBLISHED).order_by("date_published")

    def by_priority(self):
        """
        Order posts by creation date, each one being delayed by as many days as its priority value.
        Low priority posts are thus overtaken by more urgent ones, but not indefinitely.
        """
        delay = models.ExpressionWrapper(
            models.F("priority") * models.Value(timedelta(days=1)), output_field=models.DurationField()
        )
        return self.order_by(models.ExpressionWrapper(models.F("date_created") + delay, models.DateTimeField()))

    def get_tags_list(self, by_number=False, relative=True):
        """
        Return a list of every tag that occured in at least one post.
        This list is composed of couples (tag_name, number_of_posts).

        :param by_number: If True, the list is sorted by the number of posts instead of by names
        :param relative: If True, the number of posts will be a percentage wrt.
        biggest value occuring in the list.
        :return: A list of (tag_name, number_of_posts)
        """

        count = Counter(tag for post in self.all() for tag in post.tags_list())

        if relative and count:
            max_value = max(count.values())
            count = {k: math.log10(100 * v / max_value) for k, v in count.items()}

        if by_number:
            return sorted(count.items(), key=lambda item: -item[1])
        return sorted(count.items())


class BlogPost(models.Model):
    STATUS_DRAFT = 1
    STATUS_SUBMITTED = 2
    STATUS_APPROVED = 3
    STATUS_PUBLISHED = 4
    STATUS_HIDDEN = 5

    STATUS_CHOICES = (
        (STATUS_DRAFT, "Brouillon"),
        (STATUS_SUBMITTED, "Proposé"),
        (STATUS_APPROVED, "Validé"),
        (STATUS_PUBLISHED, "Publié"),
        (STATUS_HIDDEN, "Masqué"),
    )

    # Values are numbers of days, see BlogPostQuerySet.by_priority()
    PRIORITY_VERY_HIGH = 1
    PRIORITY_HIGH = 2
    PRIORITY_NORMAL = 5
    PRIORITY_LOW = 8
    PRIORITY_VERY_LOW = 14

    PRIORITY_CHOICES = (
        (PRIORITY_VERY_HIGH, "Urgente"),
        (PRIORITY_HIGH, "Haute"),
        (PRIORITY_NORMAL, "Normale"),
        (PRIORITY_LOW, "Faible"),
        (PRIORITY_VERY_LOW, "Très faible"),
    )

    title = models.CharField(verbose_name="Titre", max_length=100)
    slug = models.SlugField(max_length=120, unique=False)
    tags = models.CharField(
        verbose_name="Étiquettes", max_length=100, blank=True, help_text="Étiquettes associées, séparées par un espace."
    )
    abstract = models.TextField(verbose_name="Chapeau", help_text="Mis en page avec Markdown.")
    text = models.TextField(verbose_name="Contenu", help_text="Mis en page avec Markdown.", blank=True)
    author = models.ForeignKey(User, verbose_name="Auteur", on_delete=models.CASCADE)
    date_created = models.DateTimeField(verbose_name="Date de création", auto_now_add=True)
    approved_by = models.ForeignKey(
        User, verbose_name="Validateur", blank=True, null=True, related_name="+", on_delete=models.CASCADE
    )
    date_approved = models.DateTimeField(verbose_name="Date de validation", blank=True, null=True)
    date_published = models.DateTimeField(verbose_name="Date de publication", blank=True, null=True)
    date_modified = models.DateTimeField(
        verbose_name="Date de dernière modification", blank=True, null=True, auto_now=True
    )
    priority = models.SmallIntegerField(verbose_name="Priorité", choices=PRIORITY_CHOICES, default=PRIORITY_NORMAL)
    status = models.SmallIntegerField(verbose_name="État", choices=STATUS_CHOICES, default=STATUS_DRAFT)

    objects = BlogPostQuerySet.as_manager()

    class Meta:
        get_latest_by = "date_published"
        ordering = ["-date_published"]
        verbose_name = "Billet"
        permissions = (("can_approve", "Peut valider"),)

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        """
        Override save behavior by computing the value of the slug field.
        """

        self.slug = slugify(self.title)
        return super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("blog_post_show", kwargs={"pk": self.pk})

    def main_link(self):
        """
        Return the first link in the abstract.
        """
        matches = re.search(RE_BARE_URL, self.abstract)
        return matches.group(0) if matches else None

    def get_icon(self):
        """
        Return the first icon that can be associated to this post based on the tag list..
        """

        return next((POST_ICONS[tag] for tag in self.tags_list() if tag in POST_ICONS), "fa-solid fa-question")

    def get_next(self):
        """Return the next published post."""

        return BlogPost.objects.published().filter(date_published__gt=self.date_published).first()

    def get_previous(self):
        """Return the previous published post."""

        return BlogPost.objects.published().filter(date_published__lt=self.date_published).last()

    def can_be_viewed_by(self, user):
        """
        Return True if given user has access to current post.
        :param user: user to challenge
        :return: True or False
        """

        is_owner = self.author == user
        if not user.has_perm("blog.can_approve"):
            return is_owner and (
                (self.status == BlogPost.STATUS_DRAFT)
                or (self.is_quickshare() and self.status == BlogPost.STATUS_PUBLISHED)
            )
        return (is_owner and self.status == BlogPost.STATUS_DRAFT) or (self.status > BlogPost.STATUS_DRAFT)

    def change_status(self, user, new_status):
        """
        Save the fact that given user has changed the current status to new_status, and update the
        notifications of the staff and of the author.
        :param user: User that makes the request
        :param new_status: New status (see STATUS_* constants)
        :return: None
        """

        if new_status == BlogPost.STATUS_DRAFT:
            self.author = user

        if self.status < BlogPost.STATUS_SUBMITTED <= new_status:
            self.date_created = now()

        if self.status < BlogPost.STATUS_APPROVED <= new_status:
            self.approved_by = user
            self.date_approved = now()

        if self.status < BlogPost.STATUS_PUBLISHED <= new_status:
            self.date_published = now()

        already_approved = self.status == BlogPost.STATUS_APPROVED
        self.status = new_status
        self.save()

        # Whatever the new status is, the previous submission has been handled
        self.pending_notifications().mark_read()
        if new_status == BlogPost.STATUS_SUBMITTED:
            self.notify_submission()
        elif new_status == BlogPost.STATUS_APPROVED and not already_approved:
            self.notify_approval(user)

    def pending_notifications(self):
        """
        Return the notifications that ask the staff to handle this post.
        """
        return Notification.objects.filter(app="blog", key=f"pending-{self.pk}")

    def notify_submission(self):
        """
        Send a notification to every user in BlogTeam.
        """
        for recipient in User.objects.filter(groups__name="BlogTeam"):
            Notification.objects.get_or_create(
                recipient=recipient,
                title="Billet à valider",
                description=format_html(
                    "Le billet <em>{}</em> proposé par {} est en attente de validation.", self.title, self.author
                ),
                action=reverse("blog_pending_edit", kwargs={"pk": self.pk}),
                app="blog",
                key=f"pending-{self.pk}",
            )

    def notify_approval(self, user):
        """
        Warn the author that his post has been accepted EXCEPT if author = user.
        """
        if self.author != user:
            Notification.objects.get_or_create(
                recipient=self.author,
                title="Billet bientôt publié !",
                description=format_html("<em>{}</em>, accepté par {}.", self.title, user.get_username()),
                app="blog",
                key=f"approved-{self.pk}",
            )

    def tags_list(self):
        """
        Return a list of tags for this post.
        :return: list of tags
        """

        return self.tags.split()

    def is_quickshare(self):
        return "quickshare" in self.tags_list()
