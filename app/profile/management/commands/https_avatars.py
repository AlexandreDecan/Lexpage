from profile.models import Profile
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

EXAMPLES = 5


def site_domains(extra=()):
    """
    Lower-case host names of the site: SITE_DOMAIN, ALLOWED_HOSTS and the `extra` domains. Wildcards ("*") are
    ignored, and ".example.org" (Django's "this domain and its subdomains") is read as "example.org".
    """
    domains = set()
    for name in [settings.SITE_DOMAIN, *settings.ALLOWED_HOSTS, *extra]:
        name = (name or "").strip().lower().lstrip(".")
        if name and "*" not in name:
            domains.add(name)
    return domains


def https_version(avatar, domains):
    """Return the https:// version of an http:// avatar URL hosted on one of `domains`, or None."""
    try:
        parts = urlsplit(avatar)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if parts.scheme.lower() != "http" or host not in domains or port not in (None, 80):
        return None
    netloc = parts.netloc.rsplit("@", 1)[0] + "@" if "@" in parts.netloc else ""
    netloc += f"[{host}]" if ":" in host else host
    return urlunsplit(("https", netloc, parts.path, parts.query, parts.fragment))


class Command(BaseCommand):
    help = (
        "Rewrite as https:// the avatars stored as http://<domain of the site> (avatars uploaded before the site "
        "moved to HTTPS). Avatars hosted elsewhere are never modified. Idempotent."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--domain",
            action="append",
            default=[],
            help="Additional domain whose http:// avatars are rewritten (repeatable). "
            "SITE_DOMAIN and ALLOWED_HOSTS are always included.",
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="Only show the number of avatars concerned and a few examples."
        )

    def handle(self, *args, **options):
        domains = site_domains(options["domain"])
        max_length = Profile._meta.get_field("avatar").max_length
        changes = []
        too_long = 0
        for pk, avatar in Profile.objects.filter(avatar__istartswith="http://").values_list("pk", "avatar").iterator():
            new_avatar = https_version(avatar, domains)
            if new_avatar is None:
                continue
            if len(new_avatar) > max_length:
                too_long += 1
                continue
            changes.append((pk, avatar, new_avatar))

        self.stdout.write(f"Domaines du site : {', '.join(sorted(domains))}")
        verb = "à réécrire" if options["dry_run"] else "réécrits"
        self.stdout.write(f"{len(changes)} avatar(s) en http:// {verb} en https://.")
        for _pk, old, new in changes[:EXAMPLES]:
            self.stdout.write(f"  {old} -> {new}")
        if len(changes) > EXAMPLES:
            self.stdout.write(f"  ... et {len(changes) - EXAMPLES} autre(s).")
        if too_long:
            self.stdout.write(
                self.style.WARNING(f"{too_long} avatar(s) ignoré(s) : l'adresse https:// serait trop longue.")
            )

        if options["dry_run"]:
            self.stdout.write("(--dry-run : rien n'a été modifié)")
            return
        with transaction.atomic():
            for pk, _old, new in changes:
                # update() : ni signaux ni sauvegarde des autres champs.
                Profile.objects.filter(pk=pk).update(avatar=new)
