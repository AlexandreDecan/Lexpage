"""
Generate a large volume of fake data, to rehearse a production migration (scripts/rehearse_migration.sh).

IMPORTANT: this module must stay compatible with BOTH Python 3.6 / Django 2.0 (the legacy code base on
`master`, on which the data is generated before migrating) and the current stack. Do not use syntax or APIs
newer than Python 3.6 / Django 2.0. Everything is created with `bulk_create`, so no signal is fired: the
denormalized fields (Thread.number, Thread.last_message, ...) are computed by hand.

No real data is used: names, texts and e-mail addresses are made up (example.org).
"""

import datetime
import random
from contextlib import contextmanager
from profile.models import ActivationKey, Profile

from blog.models import POST_ICONS, BlogPost
from board.models import BlogBoardLink, Flag, MessageHistory
from board.models import Message as BoardMessage
from board.models import Thread as BoardThread
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone
from django.utils.text import slugify
from messaging.models import Message as PrivateMessage
from messaging.models import MessageBox
from messaging.models import Thread as PrivateThread
from minichat.models import Message as MinichatMessage
from notifications.models import Notification
from slogan.models import Slogan

WORDS = [
    "alors",
    "aussi",
    "avec",
    "beaucoup",
    "bientôt",
    "blague",
    "bonjour",
    "café",
    "chaque",
    "cinéma",
    "code",
    "comme",
    "demain",
    "déjà",
    "dernier",
    "développeur",
    "écrire",
    "élève",
    "été",
    "film",
    "forum",
    "français",
    "génial",
    "heure",
    "idée",
    "image",
    "jouer",
    "journée",
    "lecture",
    "livre",
    "maison",
    "message",
    "musique",
    "nouveau",
    "où",
    "partager",
    "photo",
    "pourquoi",
    "question",
    "réponse",
    "réseau",
    "sérieux",
    "site",
    "soirée",
    "télé",
    "très",
    "trouver",
    "vidéo",
    "voyage",
    "week-end",
    "zéro",
    "œuvre",
    "naïf",
    "garçon",
    "noël",
    "théâtre",
    "événement",
    "ordinateur",
    "clavier",
    "souris",
    "écran",
    "logiciel",
    "libre",
    "linux",
    "python",
    "django",
    "serveur",
    "base",
    "données",
    "migration",
]
FIRST_NAMES = [
    "Alice",
    "Bruno",
    "Chloé",
    "Dimitri",
    "Élodie",
    "François",
    "Gaëlle",
    "Hugo",
    "Inès",
    "Jérôme",
    "Léa",
    "Mathieu",
    "Noémie",
    "Olivier",
    "Zoé",
]
CITIES = ["Bruxelles", "Liège", "Namur", "Mons", "Paris", "Lyon", "Genève", "Québec", "Lausanne", "Lille"]


@contextmanager
def manual_dates(*pairs):
    """Disable auto_now_add / auto_now of the given (model, field name) so that explicit dates are kept."""
    saved = []
    for model, name in pairs:
        field = model._meta.get_field(name)
        saved.append((field, field.auto_now_add, field.auto_now))
        field.auto_now_add = False
        field.auto_now = False
    try:
        yield
    finally:
        for field, auto_now_add, auto_now in saved:
            field.auto_now_add = auto_now_add
            field.auto_now = auto_now


def set_last_message(thread_model, message_model):
    """Thread.last_message is a ForeignKey without database constraint: set it once the messages exist."""
    table, message_table = thread_model._meta.db_table, message_model._meta.db_table
    sql = (
        f"UPDATE {table} SET last_message_id = (SELECT MAX(m.id) FROM {message_table} m WHERE m.thread_id = {table}.id)"
    )
    with connection.cursor() as cursor:
        cursor.execute(sql)


class Command(BaseCommand):
    help = "Generate fake users, posts, board threads, conversations, minichat messages, notifications and slogans."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Required when DEBUG is False.")
        parser.add_argument("--scale", type=float, default=1.0, help="Volume multiplier (default: 1).")
        parser.add_argument("--seed", type=int, default=42, help="Seed of the random generator (default: 42).")
        parser.add_argument("--prefix", default="fake", help="Prefix of the generated usernames (default: fake).")
        parser.add_argument(
            "--password",
            default="rehearsal-password",
            help="Password of the user '<prefix>_login' that the smoke tests use to log in.",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("Refusing to generate fake data while DEBUG is False without --force.")

        self.rng = random.Random(options["seed"])
        self.prefix = options["prefix"]
        self.now = timezone.now().replace(microsecond=0)
        scale = options["scale"]

        if User.objects.filter(username__startswith=self.prefix + "_").exists():
            raise CommandError(f"Users with the prefix '{self.prefix}_' already exist.")

        def n(value):
            return max(1, int(value * scale))

        with transaction.atomic():
            users = self.create_users(n(5000), options["password"])
            posts = self.create_posts(users, n(2000))
            threads = self.create_board(users, posts, n(1500), n(40000))
            self.create_messaging(users, n(1000), n(4000))
            self.create_minichat(users, n(50000))
            self.create_notifications(users, n(20000))
            self.create_slogans(n(1000))
            self.create_sessions(n(5000))
        self.stdout.write(f"Fake data generated ({len(threads)} board threads).")

    # Helpers

    def date(self, max_days):
        """A random naive datetime in the last `max_days` days."""
        return self.now - datetime.timedelta(seconds=self.rng.randint(0, max_days * 86400))

    def words(self, count):
        return " ".join(self.rng.choice(WORDS) for _ in range(count))

    def sentence(self):
        text = self.words(self.rng.randint(4, 14))
        return text[0].upper() + text[1:] + self.rng.choice([".", "...", " !", " ?"])

    def paragraphs(self, count, bbcode=False):
        result = []
        for _ in range(count):
            text = " ".join(self.sentence() for _ in range(self.rng.randint(1, 5)))
            if bbcode and self.rng.random() < 0.3:
                text = f"[b]{text}[/b] :) http://www.example.org/{self.rng.randint(1, 10000)}"
            result.append(text)
        return "\n\n".join(result)

    # Creators

    def create_users(self, count, password):
        hashed = make_password(password)  # computed once: hashing thousands of passwords would be slow
        users = []
        for i in range(count):
            joined = self.date(3650)
            users.append(
                User(
                    username=f"{self.prefix}_{i:06d}",
                    first_name=self.rng.choice(FIRST_NAMES),
                    last_name="Test",
                    email=f"{self.prefix}_{i:06d}@example.org",
                    password=hashed,
                    is_active=self.rng.random() > 0.02,
                    date_joined=joined,
                    last_login=joined + datetime.timedelta(days=self.rng.randint(0, 300)) if i % 3 else None,
                )
            )
        users.append(
            User(
                username=self.prefix + "_login",
                email=self.prefix + "_login@example.org",
                password=hashed,
                date_joined=self.date(3650),
            )
        )
        User.objects.bulk_create(users, batch_size=1000)

        themes = [theme for theme, _ in settings.THEMES["ALL"]]
        countries = [value for value, _ in Profile.COUNTRY_CHOICES]
        profiles = []
        for user in users:
            profiles.append(
                Profile(
                    user=user,
                    gender=self.rng.choice(["M", "F", ""]),
                    country=self.rng.choice(countries),
                    city=self.rng.choice(CITIES),
                    website_name=self.rng.choice(["", "Mon site"]),
                    birthdate=datetime.date(
                        self.rng.randint(1950, 2005), self.rng.randint(1, 12), self.rng.randint(1, 28)
                    ),
                    avatar=self.rng.choice(["", f"https://example.org/avatars/{user.pk}.png"]),
                    last_visit=self.date(60),
                    theme=self.rng.choice(themes + [None]),
                )
            )
        Profile.objects.bulk_create(profiles, batch_size=1000)

        keys = [
            ActivationKey(user=user, key=f"{self.rng.getrandbits(160):040x}") for user in users if not user.is_active
        ]
        ActivationKey.objects.bulk_create(keys, batch_size=1000)
        return users

    def create_posts(self, users, count):
        tags_pool = sorted(POST_ICONS)
        posts = []
        with manual_dates((BlogPost, "date_created"), (BlogPost, "date_modified")):
            for i in range(count):
                created = self.date(2500)
                status = self.rng.choices(
                    [
                        BlogPost.STATUS_PUBLISHED,
                        BlogPost.STATUS_DRAFT,
                        BlogPost.STATUS_SUBMITTED,
                        BlogPost.STATUS_APPROVED,
                    ],
                    weights=[90, 4, 3, 3],
                )[0]
                title = f"{self.sentence()[:60].rstrip('.!? ')} {i}"
                published = status == BlogPost.STATUS_PUBLISHED
                posts.append(
                    BlogPost(
                        title=title,
                        slug=slugify(title),
                        tags=" ".join(self.rng.sample(tags_pool, self.rng.randint(1, 4))),
                        abstract=self.paragraphs(1) + f"\n\nhttps://www.example.org/{i}",
                        text=self.paragraphs(self.rng.randint(0, 6)),
                        author=self.rng.choice(users),
                        date_created=created,
                        date_modified=created,
                        approved_by=self.rng.choice(users) if status >= BlogPost.STATUS_APPROVED else None,
                        date_approved=created if status >= BlogPost.STATUS_APPROVED else None,
                        date_published=created + datetime.timedelta(hours=1) if published else None,
                        status=status,
                    )
                )
        BlogPost.objects.bulk_create(posts, batch_size=500)
        return posts

    def create_board(self, users, posts, thread_count, message_count):
        average = max(1.0, float(message_count) / thread_count)
        threads = []
        with manual_dates((BoardThread, "date_created")):
            for i in range(thread_count):
                title = f"{self.sentence()[:60].rstrip('.!? ')} {i}"
                threads.append(
                    BoardThread(
                        title=title[:80],
                        slug=slugify(title)[:90],
                        number=max(1, int(self.rng.expovariate(1.0 / average))),
                        date_created=self.date(2500),
                    )
                )
            BoardThread.objects.bulk_create(threads, batch_size=500)

        messages = []
        with manual_dates((BoardMessage, "date")):
            for thread in threads:
                moment = thread.date_created
                for _ in range(thread.number):
                    moment += datetime.timedelta(seconds=self.rng.randint(30, 86400))
                    messages.append(
                        BoardMessage(
                            author=self.rng.choice(users),
                            thread=thread,
                            text=self.paragraphs(self.rng.randint(1, 3), bbcode=True),
                            moderated=self.rng.random() < 0.01,
                            date=min(moment, self.now),
                        )
                    )
            BoardMessage.objects.bulk_create(messages, batch_size=1000)

        set_last_message(BoardThread, BoardMessage)

        # Edit history, flags (one per user and thread) and links between posts and threads.
        edited = self.rng.sample(messages, min(len(messages), max(1, len(messages) // 100)))
        with manual_dates((MessageHistory, "date")):
            MessageHistory.objects.bulk_create(
                [MessageHistory(message=m, edited_by=m.author, date=m.date, text="-ancien\n+nouveau") for m in edited],
                batch_size=500,
            )
        seen = set()
        flags = []
        for message in self.rng.sample(messages, min(len(messages), max(1, len(messages) // 5))):
            key = (message.author_id, message.thread_id)
            if key not in seen:
                seen.add(key)
                flags.append(Flag(user=message.author, thread=message.thread, message=message))
        Flag.objects.bulk_create(flags, batch_size=1000)

        published = [post for post in posts if post.status == BlogPost.STATUS_PUBLISHED]
        links = [
            BlogBoardLink(thread=thread, post=post)
            for thread, post in zip(  # noqa: B905 -- strict= does not exist before Python 3.10
                threads, self.rng.sample(published, min(len(published), len(threads), 300))
            )
        ]
        BlogBoardLink.objects.bulk_create(links[:300], batch_size=500)
        return threads

    def create_messaging(self, users, thread_count, message_count):
        threads = []
        for i in range(thread_count):
            threads.append(PrivateThread(title=f"Conversation {self.words(3)} {i}"[:60]))
        PrivateThread.objects.bulk_create(threads, batch_size=500)

        boxes, messages = [], []
        per_thread = max(1, message_count // thread_count)
        with manual_dates((PrivateMessage, "date")):
            for thread in threads:
                members = self.rng.sample(users, self.rng.randint(2, 4))
                for member in members:
                    boxes.append(
                        MessageBox(
                            user=member,
                            thread=thread,
                            date_read=self.date(300) if self.rng.random() < 0.7 else MessageBox.DEFAULT_UNREAD_DATE,
                            is_starred=self.rng.random() < 0.05,
                            status=self.rng.choice([MessageBox.STATUS_NORMAL] * 8 + [MessageBox.STATUS_ARCHIVED]),
                        )
                    )
                moment = self.date(800)
                for _ in range(self.rng.randint(1, 2 * per_thread - 1)):
                    moment += datetime.timedelta(seconds=self.rng.randint(60, 86400))
                    messages.append(
                        PrivateMessage(
                            author=self.rng.choice(members),
                            thread=thread,
                            text=self.paragraphs(self.rng.randint(1, 2)),
                            date=min(moment, self.now),
                        )
                    )
            PrivateMessage.objects.bulk_create(messages, batch_size=1000)
        MessageBox.objects.bulk_create(boxes, batch_size=1000)

        set_last_message(PrivateThread, PrivateMessage)

    def create_minichat(self, users, count):
        messages = []
        with manual_dates((MinichatMessage, "date")):
            for _ in range(count):
                text = self.sentence()
                if self.rng.random() < 0.1:
                    text = f"@{self.rng.choice(users).username} {text}"
                messages.append(MinichatMessage(user=self.rng.choice(users), text=text[:180], date=self.date(1100)))
            MinichatMessage.objects.bulk_create(messages, batch_size=1000)

    def create_notifications(self, users, count):
        apps = ["blog", "messaging", "board", "profile", "slogan", "minichat", "info", "reminder"]
        notifications = []
        with manual_dates((Notification, "date")):
            for i in range(count):
                app = self.rng.choice(apps)
                notifications.append(
                    Notification(
                        title=f"Notification {i}",
                        description=self.sentence()[:255],
                        action="/posts/",
                        recipient=self.rng.choice(users),
                        app=app,
                        key=str(i),  # unique (app, key, recipient)
                        date=self.date(200),
                    )
                )
            Notification.objects.bulk_create(notifications, batch_size=1000)

    def create_slogans(self, count):
        slogans = []
        with manual_dates((Slogan, "date")):
            for _ in range(count):
                slogans.append(
                    Slogan(
                        author=self.rng.choice(FIRST_NAMES),
                        slogan=self.sentence(),
                        date=self.date(3000).date(),
                        is_visible=self.rng.random() < 0.9,
                    )
                )
            Slogan.objects.bulk_create(slogans, batch_size=1000)

    def create_sessions(self, count):
        store = SessionStore()
        expire = self.now + datetime.timedelta(days=30)
        sessions = [
            Session(
                session_key=f"{self.rng.getrandbits(128):032x}",
                session_data=store.encode({"incognito": False, "number": i}),
                expire_date=expire,
            )
            for i in range(count)
        ]
        Session.objects.bulk_create(sessions, batch_size=1000)
