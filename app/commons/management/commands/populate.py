"""
Populate a development database with a small amount of readable content, for the person who tests the site.

That person is the most recent active superuser, i.e. the one created by "scripts/dev.sh init", unless --user is given.
The content revolves around them: mentions, conversations, drafts, posts to approve, discussions read or not, etc.
Unlike generate_fake_data, which is about volume, the content is created through the models, so that their signals send
the same notifications as the site.
"""

import datetime
from io import StringIO

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.urls import reverse
from django.utils.timezone import now

from aldp import counting, game, texts
from aldp.models import Season
from aldp.results import Results
from blog.models import BlogPost
from board.models import BlogBoardLink, Flag, MessageHistory
from board.models import Message as BoardMessage
from board.models import Thread as BoardThread
from board.signals import moderation_notification_key
from events.models import Event
from helpers.dates import today
from messaging.models import Message as PrivateMessage
from messaging.models import MessageBox
from messaging.models import Thread as PrivateThread
from minichat.models import Message as MinichatMessage
from notifications.models import Notification
from slogan.models import Slogan

from .generate_fake_data import manual_dates

EMAIL_DOMAIN = "populate.example.org"  # Also identifies the accounts created by this command
PASSWORD = "populate"

# In the contents below, ME is the person who tests the site, both as an author and in the texts
ME = "{me}"

HOUR = 1
DAY = 24

BELGIUM, CANADA, FRANCE, SWITZERLAND = 28, 45, 75, 225  # See Profile.COUNTRY_CHOICES

# username, gender, country, city, birthdate (or number of days until the birthday), avatar color, last visit (in hours)
USERS = [
    ("Capucine", "F", BELGIUM, "Namur", 0, "tomato", 0),
    ("Tonton_Marcel", "M", BELGIUM, "Liège", (1961, 5, 12), "teal", 0),
    ("Zoubida", "F", FRANCE, "Lyon", 1, "orchid", 0),
    ("octave", "M", FRANCE, "Lille", (1990, 9, 3), "", 0),
    ("Mirabelle", "F", FRANCE, "Metz", (1994, 8, 21), "goldenrod", 2 * HOUR),
    ("GrosMinet", "M", BELGIUM, "Mons", (1985, 2, 7), "slateblue", 5 * HOUR),
    ("Philibert", "", SWITZERLAND, "Lausanne", None, "", 9 * HOUR),
    ("Sidonie", "F", CANADA, "Québec", (1979, 11, 30), "seagreen", 1 * DAY),
    ("jean-mi", "M", FRANCE, "", None, "", 3 * DAY),
    ("Pamplemousse", "", BELGIUM, "Bruxelles", (2000, 6, 18), "salmon", 6 * DAY),
    ("Barnabé", "M", None, "", None, "steelblue", 40 * DAY),
    ("Hortense", "F", FRANCE, "Nantes", (1972, 4, 2), "", 300 * DAY),
]

# author, hours ago, tags, title, abstract, text
PUBLISHED_POSTS = [
    (
        "Capucine",
        3 * HOUR,
        "bouffe astuces",
        "La science de la frite parfaite",
        "Deux cuissons, pas une de moins : [cet article](https://www.example.org/frites) explique enfin **pourquoi**.",
        "## En résumé\n\n1. Une première cuisson à 150 °C, pour cuire l'intérieur.\n2. Un long repos.\n3. Une seconde "
        "à 180 °C, pour la croûte.\n\n> La frite est un plat, pas un accompagnement.\n\nLe débat sur la sauce reste "
        "ouvert :-D",
    ),
    (
        "octave",
        8 * HOUR,
        "musique quickshare",
        "Des sons de modem",
        "Une [heure de sons de modem 56k](https://www.example.org/modem) pour s'endormir. #musique",
        "",
    ),
    (
        "Zoubida",
        1 * DAY + 2,
        "sciences animaux",
        "Les poulpes rêvent-ils ?",
        "Des chercheurs ont filmé un poulpe qui change de couleur en dormant. "
        "[La vidéo](https://www.example.org/poulpe) est hypnotisante.",
        "",
    ),
    (
        ME,
        2 * DAY,
        "geek code",
        "Pourquoi j'écris encore du HTML à la main",
        "Un petit plaidoyer pour les pages web qui tiennent en *un seul fichier*.",
        "Pas de compilation, pas de dépendances :\n\n```\n<h1>Bonjour</h1>\n<p>Et voilà.</p>\n```\n\nEt vous, "
        "qu'utilisez-vous ?",
    ),
    (
        "Tonton_Marcel",
        3 * DAY,
        "voyage photo",
        "Traverser la Belgique à vélo",
        "Quatre jours, 300 km et beaucoup de pluie : [le récit complet](https://www.example.org/velo).",
        "- Jour 1 : Liège, Huy\n- Jour 2 : Huy, Namur\n- Jour 3 : Namur, Bruxelles\n- Jour 4 : Bruxelles, Ostende",
    ),
    (
        "Mirabelle",
        5 * DAY,
        "livre lecture",
        "Dix romans à lire sous la couette",
        "Une [sélection](https://www.example.org/romans) pour les soirées d'hiver, sans spoiler.",
        "",
    ),
    (
        ME,
        6 * DAY,
        "jeu quickshare",
        "Un démineur en 3D",
        "Un [démineur en 3D](https://www.example.org/demineur), adieu la productivité. #jeu",
        "",
    ),
    (
        "GrosMinet",
        9 * DAY,
        "humour internet",
        "Le musée des pages 404",
        "Quelqu'un [collectionne les pages d'erreur](https://www.example.org/404) les plus originales du web.",
        "",
    ),
    (
        "Sidonie",
        14 * DAY,
        "carte monde",
        "Une carte des noms de villages absurdes",
        "De Silly à Condom, [une carte interactive](https://www.example.org/villages) pour préparer ses vacances.",
        "",
    ),
    (
        "Philibert",
        21 * DAY,
        "énigme casse-tête",
        "L'énigme du berger",
        "Un berger a 17 moutons, tous meurent sauf 9. Combien lui en reste-t-il ?",
        "La réponse est dans la question. Réfléchissez avant de répondre dans les commentaires ;-)",
    ),
    (
        "Capucine",
        35 * DAY,
        "film vidéo",
        "Un court-métrage tourné avec un grille-pain",
        "Sept minutes [étonnamment émouvantes](https://www.example.org/grille-pain).",
        "",
    ),
    (
        "octave",
        50 * DAY,
        "statistique graphique",
        "Trente ans de météo en un graphique",
        "Le résultat est [très joli et un peu inquiétant](https://www.example.org/meteo).",
        "",
    ),
]

# title, hours ago, title of the related post, number of messages read by ME (None: never opened, -1: all), messages,
# as (author, number of hours after the previous one, text)
THREADS = [
    (
        "Billet - La science de la frite parfaite",
        2.8,
        "La science de la frite parfaite",
        None,
        [
            ("Tonton_Marcel", 0, "Et la graisse de bœuf ? L'article n'en parle [b]même pas[/b] !"),
            ("Zoubida", 0.5, "[quote=Tonton_Marcel]Et la graisse de bœuf ?[/quote]\nCertains sont végétariens :-p"),
            ("Mirabelle", 0.5, "Mayonnaise. Fin du débat."),
            ("GrosMinet", 0.5, "@{me}, tu avais une recette de sauce andalouse, non ? On la veut !"),
        ],
    ),
    (
        "Billet - Pourquoi j'écris encore du HTML à la main",
        46,
        "Pourquoi j'écris encore du HTML à la main",
        3,
        [
            ("octave", 0, "Enfin quelqu'un qui le dit ! Mon site fait 4 ko et il a survécu à trois serveurs."),
            ("Philibert", 2, "Joli, mais bon courage avec 200 pages :-/"),
            (ME, 1, "[quote=Philibert]bon courage avec 200 pages[/quote]\nC'est là que [code]sed[/code] intervient."),
            ("Capucine", 20, "[quote={me}]C'est là que [code]sed[/code] intervient.[/quote]\nTu es irrécupérable :-D"),
            ("Sidonie", 12, "Je confirme, @{me} est irrécupérable. Très bon billet cela dit !"),
        ],
    ),
    (
        "Qui vient au repas annuel ?",
        4 * DAY,
        None,
        4,
        [
            (
                "Capucine",
                0,
                "Bonjour à tous,\n\nJe propose [b]Namur[/b] cette année. Répondez avec :\n"
                "[code]\nPrésent : oui / non\nAllergies : ...\n[/code]\nMerci !",
            ),
            ("Tonton_Marcel", 3, "Présent : oui\nAllergies : les légumes"),
            (ME, 5, "Présent : oui\nAllergies : aucune"),
            ("Sidonie", 8, "Un peu loin de Québec... Je serai avec vous en pensée :'("),
            ("Zoubida", 24, "J'en suis ! @{me}, tu passes par Lyon ? On pourrait covoiturer."),
            ("Capucine", 20, "On est déjà cinq, je réserve une grande table."),
            ("jean-mi", 10, "Je dois vérifier avec le chat."),
        ],
    ),
    (
        "Votre dernier film",
        20 * DAY,
        None,
        -1,
        [
            ("Mirabelle", 0, "Quel est le dernier film que vous avez vu, et qu'en avez-vous pensé ?"),
            ("GrosMinet", 6, "Un film d'horreur. [spoiler]Le tueur était le facteur.[/spoiler]"),
            ("Mirabelle", 1, "Merci pour la balise spoiler, pour une fois."),
            (ME, 30, "Un documentaire sur les phares. C'était [i]lumineux[/i]."),
            ("octave", 2, "[sign=:-(]Dehors ![/sign]"),
            ("Barnabé", 50, "Rien vu depuis 2009, je suis resté bloqué sur une série."),
        ],
    ),
    (
        "Mon ordinateur fait un bruit de tondeuse",
        30 * HOUR,
        None,
        None,
        [
            ("jean-mi", 0, "Bonjour, depuis hier mon PC fait un bruit de tondeuse. Que faire ?"),
            ("octave", 1, "Le ventilateur, sûrement. Tu l'as dépoussiéré quand pour la dernière fois ?"),
            ("jean-mi", 1, "Il faut les dépoussiérer ? o_O"),
            ("Philibert", 4, "Un tuto très clair : https://www.example.org/depoussierer"),
            ("jean-mi", 18, "J'ai retiré l'équivalent d'un hamster. Il ne fait plus de bruit, merci !"),
        ],
    ),
    (
        "Proposition de nouveaux smileys",
        12 * DAY,
        None,
        2,
        [
            ("Pamplemousse", 0, "Il manque un smiley [color=tomato]pamplemousse[/color]. C'est une urgence."),
            (ME, 10, "Il y a déjà trop de smileys, et celui qui n'est pas d'accord est un gros nul !!!"),
            ("Pamplemousse", 1, "Oh. D'accord :'(("),
            ("Tonton_Marcel", 2, "Allons, allons. Je vote [size=1.5em]pour[/size]."),
        ],
    ),
    (
        "Vos raccourcis clavier indispensables",
        60 * DAY,
        None,
        None,
        [
            ("Philibert", 0, "Je commence : [b]Ctrl+Maj+T[/b], pour rouvrir l'onglet fermé trop vite."),
            ("Hortense", 40, "Alt+F4, quand la réunion s'éternise."),
        ],
    ),
    (
        "Présentations",
        90 * DAY,
        None,
        -1,
        [
            ("Capucine", 0, "Les nouveaux peuvent se présenter ici !"),
            ("Pamplemousse", 30, "Bonjour, je suis un agrume."),
            (ME, 20, "Bonjour, je teste des sites web."),
            ("Capucine", 2, "Bienvenue à vous deux :-)"),
        ],
    ),
]
MODERATED_MESSAGE = "gros nul"  # Part of the message of ME that is moderated
EDITED_MESSAGE = "Présent : oui\nAllergies : aucune"
COUNTING_THREAD = "On compte jusqu'à 100, chacun son tour"  # Long enough to have several pages
COUNTING_MESSAGES = 64

# title, other participants, read by ME?, starred?, archived?, messages, as (author, hours ago, text)
CONVERSATIONS = [
    (
        "Covoiturage pour le repas",
        ["Zoubida"],
        False,
        False,
        False,
        [
            (
                "Zoubida",
                1.5,
                "Salut {me} !\n\nJe pars de Lyon le samedi matin, il me reste [b]deux places[/b]. Partant ?",
            )
        ],
    ),
    (
        "Relecture de mon billet",
        ["Mirabelle"],
        False,
        True,
        False,
        [
            ("Mirabelle", 3 * DAY, "Tu pourrais relire mon prochain billet ? Il parle de tricot."),
            (ME, 3 * DAY - 2, "Avec plaisir, envoie !"),
            ("Mirabelle", 5, "Le voilà : https://www.example.org/brouillon\nSois honnête, mais pas trop :-p"),
        ],
    ),
    (
        "Cadeau surprise pour Capucine",
        ["Tonton_Marcel", "octave", "Sidonie"],
        True,
        False,
        False,
        [
            ("octave", 6 * DAY, "C'est bientôt l'anniversaire de Capucine. Une idée ?"),
            ("Tonton_Marcel", 6 * DAY - 3, "Une friteuse."),
            (ME, 5 * DAY, "Une friteuse, évidemment."),
            ("Sidonie", 5 * DAY - 6, "Une friteuse. Adopté à l'unanimité !"),
        ],
    ),
    (
        "Bug d'affichage sur mobile",
        ["Philibert"],
        True,
        False,
        False,
        [
            (ME, 10 * DAY, "Tu vois toujours le menu dépasser sur ton téléphone ?"),
            ("Philibert", 9 * DAY, "Non, c'est corrigé, merci."),
        ],
    ),
    (
        "Vente de mon vieux vélo",
        ["GrosMinet"],
        True,
        False,
        True,
        [
            ("GrosMinet", 45 * DAY, "Il est toujours à vendre ?"),
            (ME, 44 * DAY, "Vendu hier, désolé !"),
        ],
    ),
]

# author, hours ago, text
MINICHAT = [
    ("Hortense", 40 * DAY, "Bonnes vacances à tous !"),
    ("GrosMinet", 5 * DAY, "Quelqu'un a testé le démineur 3D ? J'y ai laissé mon après-midi"),
    (ME, 5 * DAY - 0.1, "Désolé :-D"),
    ("Sidonie", 2 * DAY, "Il neige à Québec !"),
    ("octave", 2 * DAY - 0.1, "Il pleut à Lille. Comme hier."),
    ("Philibert", 26, "Un article sur les horloges suisses : https://www.example.org/horloges"),
    ("Mirabelle", 25, "@{me} ton billet sur le HTML est top"),
    (ME, 24.8, "Merci @Mirabelle !"),
    ("Capucine", 3, "La frite parfaite est en ligne :-)"),
    ("Tonton_Marcel", 2.5, "Sans graisse de bœuf..."),
    ("Zoubida", 0.8, "Joyeux anniversaire @Capucine !"),
    ("Capucine", 0.7, "Merci ! 8-)"),
    ("octave", 0.2, "@{me} tu es là ?"),
]

# author, slogan, visible?
SLOGANS = [
    ("Capucine", "Lexpage, deux cuissons, pas une de moins.", True),
    ("octave", "Lexpage : 56k et toutes ses dents.", True),
    ("GrosMinet", "Lexpage, le seul site testé par des chats.", True),
    ("Pamplemousse", "Lexpage, 100 % pur jus.", False),
]


# Seasons of ALDP: title, description and rounds, as (introduction, questions), with the names of the players who gave
# each answer. The last round of the current season is open, and ME still has to play it.
ALDP_SITE = "http://127.0.0.1:8000"  # Links of the messages posted on the board
ALDP_PLAYERS = [ME, "Capucine", "GrosMinet", "Mirabelle", "Zoubida", "octave"]
ALDP_GUEST = "Léo"
ALDP_DISCARDED = "???"
ALDP_OPEN_UNTIL = datetime.datetime(2099, 1, 4)  # This command only runs once, but the round has to stay open
ALDP_PAST_SEASON = (
    "L'échauffement",
    "Une première saison, pour comprendre les règles.",
    [
        (
            "On commence en douceur.",
            {
                "Un fruit": {"Pomme": "Capucine Mirabelle Zoubida {me}", "Mirabelle": "octave Léo"},
                "Une couleur": {"Bleu": "Capucine Zoubida Léo", "Rouge": "Mirabelle octave", "Vert": "{me}"},
                "Un animal de la ferme": {"Vache": "Capucine Mirabelle Zoubida octave {me} Léo"},
            },
        ),
        (
            "On accélère un peu.",
            {
                "Une excuse pour arriver en retard": {"Le train": "GrosMinet Zoubida {me}", "Le réveil": "octave Léo"},
                "Un film que tout le monde a vu": {"Titanic": "GrosMinet Zoubida octave {me}", "Shrek": "Léo"},
                "Un légume": {"Carotte": "GrosMinet octave {me} Léo", "Poireau": "Zoubida"},
            },
        ),
    ],
)
ALDP_CURRENT_SEASON = (
    "Les grands classiques",
    "On reste dans le simple. Le gagnant choisira le thème de la [b]saison suivante[/b].",
    [
        (
            "Petite faim ?",
            {
                "Sur une pizza": {
                    "Mozzarella": "Capucine GrosMinet {me}",
                    "Ananas": "octave",
                    "Tomate": "Léo",
                },
                "Un fromage": {"Camembert": "Capucine GrosMinet Léo", "Comté": "{me}", ALDP_DISCARDED: "octave"},
                "Une boisson chaude": {"Café": "Capucine {me} Léo", "Thé": "GrosMinet octave"},
            },
        ),
        (
            "Il fait froid dehors, restons au chaud.",
            {
                "Un sport d'hiver": {"Ski": "Capucine Zoubida Mirabelle {me}", "Luge": "GrosMinet Léo"},
                "Une raison de rester au lit": {"Il pleut": "Capucine Zoubida", "La flemme": "GrosMinet {me} Léo"},
                "Un objet toujours perdu": {"Les clés": "Capucine Mirabelle Léo Zoubida", "Un parapluie": "{me}"},
            },
        ),
        (
            "Direction les vacances !",
            {
                "Une ville où passer un week-end": {"Rome": "Capucine Léo", "Bruges": "Mirabelle"},
                "Un objet à ne pas oublier dans sa valise": {"Brosse à dents": "Capucine", "Chargeur": "Léo"},
                "Une activité de plage": {"Château de sable": "Capucine"},
            },
        ),
    ],
)


def avatar(color):
    """
    Return an avatar (a face on a colored background) as a data URL: it does not require network access nor files, and
    is short enough for Profile.avatar.
    """
    if not color:
        return ""
    return (
        "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 8'>"
        f"<path fill='{color}' d='M0 0h8v8H0'/><path d='M2 2h1v1H2M5 2h1v1H5M2 5h4L4 6'/></svg>"
    )


class Command(BaseCommand):
    help = (
        "Populate a development database with users, posts, discussions, conversations and notifications that are "
        "relevant to the person who tests the site."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--user", help="Username of the person who tests the site (default: the most recent active superuser)."
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Refusing to populate the database while DEBUG is False.")

        self.me = self.get_tester(options["user"])
        if User.objects.filter(email__endswith=f"@{EMAIL_DOMAIN}").exists():
            raise CommandError("The database is already populated.")
        for username, *_ in USERS:
            if User.objects.filter(username__iexact=username).exists():
                raise CommandError(f"The user '{username}' already exists.")

        self.start = now()
        previous = Notification.objects.order_by("pk").last()
        self.previous_notification_pk = previous.pk if previous else 0

        # The dates are set by hand, except those of the notifications (see backdate_notifications)
        with transaction.atomic():
            with manual_dates(
                (BlogPost, "date_created"),
                (BlogPost, "date_modified"),
                (BoardThread, "date_created"),
                (BoardMessage, "date"),
                (PrivateMessage, "date"),
                (MinichatMessage, "date"),
                (Slogan, "date"),
            ):
                self.create_users()
                self.join_teams()
                self.create_posts()
                self.create_board()
                self.create_conversations()
                self.create_minichat()
                self.create_slogans()
                self.create_events()
            # Created with the current date, as on the site, then backdated
            self.create_aldp()
            self.read_old_notifications()

        self.stdout.write(
            f"Database populated for '{self.me.get_username()}'. "
            f"The password of the other users ({', '.join(user[0] for user in USERS)}) is '{PASSWORD}'."
        )

    # Helpers

    def get_tester(self, username):
        if username:
            user = User.objects.filter(username=username).first()
            if user is None:
                raise CommandError(f"The user '{username}' does not exist.")
            return user

        # The superuser of the "devel" fixture is older than any other one
        user = User.objects.filter(is_superuser=True, is_active=True).order_by("date_joined").last()
        if user is None:
            raise CommandError("There is no active superuser: run createsuperuser first, or use --user.")
        return user

    def ago(self, hours):
        return self.start - datetime.timedelta(hours=hours)

    def text(self, value):
        return value.replace(ME, self.me.get_username())

    def backdate_notifications(self, date):
        """Set the date of the notifications that were just sent, i.e. those that were not backdated yet."""
        Notification.objects.filter(pk__gt=self.previous_notification_pk, date__gte=self.start).update(date=date)

    # Creators

    def create_users(self):
        self.users = {ME: self.me}
        password = make_password(PASSWORD)  # Computed once, because it is slow
        for i, (username, gender, country, city, birthdate, color, last_visit) in enumerate(USERS):
            user = User.objects.create(
                username=username,
                email=f"user{i}@{EMAIL_DOMAIN}",
                password=password,
                date_joined=self.ago((400 + 100 * i) * DAY),
                last_login=self.ago(last_visit),
            )
            if isinstance(birthdate, int):
                # A leap year, so that every day exists
                birthdate = (today() + datetime.timedelta(days=birthdate)).replace(year=1988)
            elif birthdate:
                birthdate = datetime.date(*birthdate)
            profile = user.profile  # Created by a signal
            profile.gender = gender
            profile.country = country
            profile.city = city
            profile.birthdate = birthdate
            profile.avatar = avatar(color)
            profile.last_visit = self.ago(last_visit)
            profile.save()
            self.users[username] = user

    def join_teams(self):
        """Only the members of these groups are notified of the posts, slogans and events to approve, or run ALDP."""
        for name, permission in (
            ("BlogTeam", "blog.can_approve"),
            ("SloganTeam", "slogan.can_set_visible"),
            ("EventTeam", "events.change_event"),
            ("AldpTeam", "aldp.can_manage"),
        ):
            if self.me.has_perm(permission):
                self.me.groups.add(Group.objects.get_or_create(name=name)[0])

    def create_post(self, author, hours, status, title, tags, abstract, text="", approved_by=None):
        date = self.ago(hours)
        return BlogPost.objects.create(
            title=title,
            tags=tags,
            abstract=abstract,
            text=text,
            author=self.users[author],
            status=status,
            date_created=date,
            date_modified=date,
            approved_by=approved_by,
            date_approved=date if approved_by else None,
            date_published=date if status == BlogPost.STATUS_PUBLISHED else None,
        )

    def create_posts(self):
        self.posts = {}
        for author, hours, tags, title, abstract, text in PUBLISHED_POSTS:
            self.posts[title] = self.create_post(
                author, hours, BlogPost.STATUS_PUBLISHED, title, tags, abstract, text, approved_by=self.users[author]
            )

        # Drafts of the tester
        self.create_post(
            ME,
            4 * DAY,
            BlogPost.STATUS_DRAFT,
            "Classement des biscuits à tremper dans le café",
            "bouffe",
            "Un classement *parfaitement* objectif.",
            "1. Le spéculoos\n2. ... (à compléter)",
        )
        self.create_post(ME, 30 * DAY, BlogPost.STATUS_DRAFT, "Idée de billet", "", "À écrire un jour.")

        # Posts to approve
        for author, hours, title, tags, abstract in (
            (
                "Mirabelle",
                4,
                "Tricoter un pull pour son serveur",
                "geek humour",
                "Il fait froid dans la salle des machines : [le patron](https://www.example.org/pull) est gratuit.",
            ),
            (
                "jean-mi",
                2 * DAY,
                "Un hamster dans mon ordinateur",
                "pc animaux",
                "Ce que j'ai trouvé en ouvrant mon PC va [vous étonner](https://www.example.org/hamster).",
            ),
        ):
            post = self.create_post(author, hours, BlogPost.STATUS_SUBMITTED, title, tags, abstract)
            post.notify_submission()
            self.backdate_notifications(self.ago(hours))

        # Post of the tester, approved by someone else but not published yet
        approver = self.users["Capucine"]
        post = self.create_post(
            ME,
            20,
            BlogPost.STATUS_APPROVED,
            "Les phares de Bretagne vus du ciel",
            "photo voyage",
            "Une [série de photos](https://www.example.org/phares) à couper le souffle.",
            approved_by=approver,
        )
        post.notify_approval(approver)
        self.backdate_notifications(self.ago(18))

    def create_thread(self, title, hours, read, messages):
        date = self.ago(hours)
        thread = BoardThread.objects.create(title=title, date_created=date)
        created = []
        for author, delay, text in messages:
            date += datetime.timedelta(hours=delay)
            created.append(
                BoardMessage.objects.create(author=self.users[author], thread=thread, text=self.text(text), date=date)
            )
            self.backdate_notifications(date)
        if read is not None:
            Flag.objects.create(user=self.me, thread=thread, message=created[read if read < 0 else read - 1])
        return thread

    def create_board(self):
        for title, hours, post, read, messages in THREADS:
            thread = self.create_thread(title, hours, read, messages)
            if post:
                BlogBoardLink.objects.create(thread=thread, post=self.posts[post])

        authors = ["Capucine", "octave", ME, "GrosMinet", "Mirabelle"]
        messages = [(authors[i % len(authors)], 3 if i else 0, str(i + 1)) for i in range(COUNTING_MESSAGES)]
        self.create_thread(COUNTING_THREAD, 10 * DAY, COUNTING_MESSAGES - 10, messages)

        messages = BoardMessage.objects.filter(author=self.me)

        message = messages.get(text=EDITED_MESSAGE, thread__title="Qui vient au repas annuel ?")
        message.modify(self.me, message.text + "\n\nÉdition : je viens avec un dessert !")
        MessageHistory.objects.filter(message=message).update(date=message.date + datetime.timedelta(hours=1))

        # Same notification as board.views
        message = messages.get(text__contains=MODERATED_MESSAGE)
        message.moderated = True
        message.save()
        Notification.objects.get_or_create(
            recipient=self.me,
            title="Message modéré",
            description=(
                f"L'un de vos messages a été modéré par Capucine dans la discussion <em>{message.thread.title}</em>."
            ),
            action=message.get_absolute_url(),
            app="board",
            key=moderation_notification_key(message),
        )
        self.backdate_notifications(message.date + datetime.timedelta(hours=3))

    def create_conversations(self):
        for title, others, is_read, is_starred, is_archived, messages in CONVERSATIONS:
            thread = PrivateThread.objects.create(title=title)
            for name in [ME, *others]:
                MessageBox.objects.create(user=self.users[name], thread=thread)

            last_reads = {}
            for author, hours, text in messages:
                date = self.ago(hours)
                if author == ME:
                    # Has read the previous messages, which marks the notification as read
                    MessageBox.objects.get(user=self.me, thread=thread).mark_read()
                PrivateMessage.objects.create(author=self.users[author], thread=thread, text=self.text(text), date=date)
                self.backdate_notifications(date)
                last_reads[author] = date

            if is_read:
                MessageBox.objects.get(user=self.me, thread=thread).mark_read()
                last_reads[ME] = date
            boxes = MessageBox.objects.filter(thread=thread)
            for name, date_read in last_reads.items():
                boxes.filter(user=self.users[name]).update(date_read=date_read)
            boxes.filter(user=self.me).update(
                is_starred=is_starred,
                status=MessageBox.STATUS_ARCHIVED if is_archived else MessageBox.STATUS_NORMAL,
            )

    def create_minichat(self):
        for author, hours, text in MINICHAT:
            date = self.ago(hours)
            MinichatMessage.objects.create(
                user=self.users[author], text=self.text(text)[: MinichatMessage.MAX_LENGTH], date=date
            )
            self.backdate_notifications(date)

    def create_slogans(self):
        for i, (author, slogan, is_visible) in enumerate(SLOGANS):
            date = self.ago((len(SLOGANS) - i) * DAY)
            Slogan.objects.create(author=author, slogan=slogan, is_visible=is_visible, date=date.date())
            self.backdate_notifications(date)

    def create_events(self):
        call_command("import_events", stdout=StringIO())
        author = self.users["Mirabelle"]
        event = Event.objects.create(
            title="Journée mondiale de la mirabelle",
            dates=["20/08"],
            source=f"Proposé par {author} : ma grand-mère",
            status=Event.STATUS_PROPOSED,
        )
        event.notify_proposal(author)
        self.backdate_notifications(self.ago(7 * HOUR))

    def create_aldp(self):
        self.create_aldp_season(ALDP_PAST_SEASON, "Capucine", 70 * DAY, is_over=True)
        creator = ME if self.me.has_perm("aldp.can_manage") else "Capucine"
        self.create_aldp_season(ALDP_CURRENT_SEASON, creator, 23 * DAY, is_over=False)

    def create_aldp_season(self, content, creator, hours, is_over):
        title, description, rounds = content
        user = self.users[creator]
        season = Season(
            title=title,
            description=description,
            round_count=len(rounds) + (0 if is_over else 1),
            question_count=3,
            round_days=7,
            first_round_date=self.ago(hours - 2 * DAY).date(),
        )
        self.backdate_aldp(game.start_season(season, user, ALDP_SITE), hours, season, "date_created")
        BoardThread.objects.filter(pk=season.thread.pk).update(date_created=self.ago(hours))
        players = {name: game.join(self.users[name]) for name in ALDP_PLAYERS}
        players[ALDP_GUEST] = game.invite(ALDP_GUEST, user)

        for number, (introduction, questions) in enumerate(rounds, start=1):
            round = season.rounds.get(number=number)
            launched = hours - 2 * DAY - (number - 1) * 10 * DAY
            pks = list(round.questions.values_list("pk", flat=True))
            game.prepare_round(number, introduction, dict(zip(pks, questions, strict=True)))
            message = game.launch_round(number, ALDP_OPEN_UNTIL, user, ALDP_SITE)
            self.backdate_aldp(message, launched, round, "date_launched")
            for name, player in players.items():
                answers = {
                    pk: answer
                    for pk, groups in zip(pks, questions.values(), strict=True)
                    for answer, names in groups.items()
                    if name in names.split()
                }
                if answers:
                    game.save_answers(player, answers)

            if is_over or number < len(rounds):
                round.deadline = self.ago(launched - 7 * DAY)
                round.save(update_fields=["deadline"])
                message = self.publish_aldp_round(user)
                self.backdate_aldp(message, launched - 8 * DAY, round, "date_published")

        if is_over:
            message = game.end_season(texts.season_end(Results(season), ALDP_SITE), user)
            self.backdate_aldp(message, launched - 9 * DAY, season, "date_ended")

    def publish_aldp_round(self, user):
        round = game.lock_closed_round()
        for question in round.questions.all():
            counting.discard(question, question.groups.filter(label=ALDP_DISCARDED))
            question.is_counted = True
            question.save()
        return game.publish_round(texts.round_summary(Results(round.season, preview=round), ALDP_SITE), user)

    def backdate_aldp(self, message, hours, instance, field):
        """Set the date of what was just done: this field, the message posted on the board and the notifications."""
        date = self.ago(hours)
        type(instance).objects.filter(pk=instance.pk).update(**{field: date})
        BoardMessage.objects.filter(pk=message.pk).update(date=date)
        self.backdate_notifications(date)

    def read_old_notifications(self):
        """Keep the recent notifications of the tester unread, and mark the other ones as read."""
        Notification.objects.create(
            recipient=self.me,
            title="Bienvenue sur Lexpage",
            description="Bienvenue sur Lexpage. Pensez à compléter votre profil et à choisir un avatar !",
            action=reverse("profile_edit"),
            app="profile",
            key="new",
        )
        self.backdate_notifications(self.ago(10 * DAY))
        # Those of the conversations depend on whether these were read
        Notification.objects.filter(
            pk__gt=self.previous_notification_pk, recipient=self.me, date__lt=self.ago(3 * DAY)
        ).exclude(app="messaging").mark_read()
