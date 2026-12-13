#!/usr/bin/env python3
"""
Outils de vérification de scripts/rehearse_migration.sh. Chaque sous-commande écrit un tableau Markdown sur la
sortie standard et se termine avec un code non nul si une vérification échoue.

    rehearse_checks.py compare-counts AVANT.tsv APRES.tsv [--allow-growth TABLE ...] [--allow-change TABLE ...]
    rehearse_checks.py migration-times JOURNAL_MIGRATE
    rehearse_checks.py smoke --base-url URL --host NOM --username U --password P \
        --static-dir DIR --message-id N --post-id N --profile-user U

Le smoke test a besoin de `requests` ; les autres sous-commandes n'utilisent que la bibliothèque standard.
Lancer par exemple : uv run --no-project --with requests python -I scripts/rehearse_checks.py smoke ...
"""

import argparse
import datetime
import json
import os
import re
import struct
import sys
import zlib
from html.parser import HTMLParser


def read_counts(path):
    counts = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.rstrip("\n")
            if line:
                table, _, count = line.partition("\t")
                counts[table] = int(count)
    return counts


def compare_counts(args):
    before, after = read_counts(args.before), read_counts(args.after)
    growth = set(args.allow_growth)
    changing = set(args.allow_change)
    failures = []
    print(f"| Table | {args.before_label} | {args.after_label} | Écart | Verdict |")
    print("| --- | ---: | ---: | ---: | --- |")
    for table in sorted(set(before) | set(after)):
        b, a = before.get(table), after.get(table)
        if b is None:
            verdict = "nouvelle table"
        elif a is None:
            verdict = "TABLE DISPARUE"
            failures.append(table)
        elif a == b:
            verdict = "identique"
        elif table in growth and a > b:
            verdict = "augmentation attendue"
        elif table in changing:
            verdict = "modification attendue (migrations de Django)"
        else:
            verdict = "ÉCART INATTENDU"
            failures.append(table)
        delta = "" if b is None or a is None else f"{a - b:+d}"
        print(f"| `{table}` | {'' if b is None else b} | {'' if a is None else a} | {delta} | {verdict} |")
    total_b, total_a = sum(before.values()), sum(after.values())
    print(f"| **Total** | **{total_b}** | **{total_a}** | **{total_a - total_b:+d}** | |")
    if failures:
        print(f"\nÉchec : tables en écart inattendu ou disparues : {', '.join(failures)}", file=sys.stderr)
        return 1
    return 0


def migration_times(args):
    pattern = re.compile(r"^\s*Applying (\S+)\.\.\. OK(?: \(([\d.]+)s\))?")
    rows = []
    with open(args.log, encoding="utf-8") as handle:
        for line in handle:
            match = pattern.match(line)
            if match:
                rows.append((match.group(1), match.group(2)))
    print("| Migration | Durée |")
    print("| --- | ---: |")
    for name, seconds in rows:
        print(f"| `{name}` | {seconds + ' s' if seconds else 'n/d'} |")
    total = sum(float(seconds) for _, seconds in rows if seconds)
    print(f"| **{len(rows)} migration(s) appliquée(s)** | **{total:.3f} s** |")
    return 0


class FormValues(HTMLParser):
    """Valeurs initiales d'un formulaire HTML, comme un navigateur les enverrait sans modification."""

    def __init__(self, action):
        super().__init__()
        self.action = action
        self.values = {}
        self._in_form = False
        self._select = None
        self._select_first = None
        self._textarea = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self._in_form = a.get("action", "") == self.action or (a.get("action") in ("", None) and not self.values)
            return
        if not self._in_form:
            return
        name = a.get("name")
        if tag == "input" and name:
            kind = a.get("type", "text")
            if kind in ("checkbox", "radio"):
                if "checked" in a:
                    self.values[name] = a.get("value", "on")
            elif kind not in ("submit", "button", "file", "image", "reset"):
                self.values[name] = a.get("value", "")
        elif tag == "select" and name:
            self._select, self._select_first = name, None
        elif tag == "option" and self._select:
            value = a.get("value", "")
            if self._select_first is None:
                self._select_first = value
                self.values.setdefault(self._select, value)
            if "selected" in a:
                self.values[self._select] = value
        elif tag == "textarea" and name:
            self._textarea = name
            self.values[name] = ""

    def handle_data(self, data):
        if self._textarea:
            self.values[self._textarea] += data

    def handle_endtag(self, tag):
        if tag == "form":
            self._in_form = False
        elif tag == "select":
            self._select = None
        elif tag == "textarea":
            self._textarea = None


def tiny_png():
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    raw = b"\x00\xff\x00\x00"
    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class Smoke:
    def __init__(self, args):
        import requests

        self.args = args
        self.results = []
        self.session = requests.Session()
        # Le serveur est derrière un « reverse proxy » HTTPS simulé : en-têtes X-Forwarded-Proto et Host.
        self.session.headers.update({"Host": args.host, "X-Forwarded-Proto": "https"})

    def relax_secure_cookies(self, response):
        # Les cookies de session et CSRF sont « Secure » : on lève ce drapeau après chaque requête pour pouvoir
        # les renvoyer sur le HTTP local (un navigateur, lui, les enverra sur HTTPS).
        for cookie in self.session.cookies:
            cookie.secure = False
        return response

    def url(self, path):
        return self.args.base_url.rstrip("/") + path

    def record(self, name, ok, detail=""):
        self.results.append((name, ok, detail))

    def get(self, path, **kwargs):
        kwargs.setdefault("allow_redirects", False)
        kwargs.setdefault("timeout", 60)
        return self.relax_secure_cookies(self.session.get(self.url(path), **kwargs))

    def post(self, path, **kwargs):
        kwargs.setdefault("allow_redirects", False)
        kwargs.setdefault("timeout", 60)
        headers = {
            "Referer": f"https://{self.args.host}{path}",
            "X-CSRFToken": self.session.cookies.get("csrftoken", ""),
            **kwargs.pop("headers", {}),
        }
        return self.relax_secure_cookies(self.session.post(self.url(path), headers=headers, **kwargs))

    def check_get(self, path, expected=200, contains=None, content_type=None):
        name = f"GET {path}"
        try:
            response = self.get(path)
        except Exception as exc:  # noqa: BLE001 -- on veut un rapport, quelle que soit l'erreur réseau
            self.record(name, False, f"erreur : {exc}")
            return None
        ok = response.status_code == expected
        detail = f"HTTP {response.status_code}"
        if ok and contains is not None and contains not in response.text:
            ok, detail = False, f"HTTP {response.status_code}, texte attendu absent : {contains!r}"
        if ok and content_type is not None and content_type not in response.headers.get("Content-Type", ""):
            ok, detail = False, f"Content-Type inattendu : {response.headers.get('Content-Type')}"
        self.record(name, ok, detail)
        return response

    def run(self):
        args = self.args
        home = self.check_get("/")
        if home is not None:
            nosniff = home.headers.get("X-Content-Type-Options") == "nosniff"
            self.record(
                "En-tête X-Content-Type-Options: nosniff", nosniff, home.headers.get("X-Content-Type-Options", "absent")
            )
        # Pas de page à la racine de /posts/ : on prend les archives du mois (comme deploy.sh), la liste des
        # étiquettes et un billet publié.
        self.check_get(f"/posts/archives/{datetime.date.today():%Y/%m}/")
        self.check_get("/posts/tags/")
        if args.post_id:
            self.check_get(f"/posts/{args.post_id}/")
        self.check_get("/board/")
        self.check_get("/accounts/login/")
        if args.profile_user:
            self.check_get(f"/profile/view/{args.profile_user}/")
        self.check_get("/posts/rss/", content_type="xml")
        self.check_get("/board/rss/", content_type="xml")
        if args.message_id:
            api = self.check_get(f"/board/api/message/{args.message_id}/", content_type="json")
            if api is not None and api.status_code == 200:
                self.record("API REST : le message contient un auteur", "author" in api.json(), "")
        self.check_static()
        if args.username:
            self.check_login_logout()
        return all(ok for _, ok, _ in self.results)

    def check_static(self):
        manifest = os.path.join(self.args.static_dir, "staticfiles.json")
        try:
            with open(manifest, encoding="utf-8") as handle:
                hashed = json.load(handle)["paths"]["css/style.css"]
            path = os.path.join(self.args.static_dir, hashed)
            ok = hashed != "css/style.css" and os.path.getsize(path) > 0
            self.record("Statique haché (staticfiles.json puis static_pub)", ok, hashed)
        except Exception as exc:  # noqa: BLE001
            self.record("Statique haché (staticfiles.json puis static_pub)", False, f"erreur : {exc}")

    def check_avatar_upload(self):
        """Envoi d'un avatar : le fichier doit atterrir dans static_pub/images/avatars (servi par le proxy)."""
        page = self.check_get("/profile/edit/")
        if page is None or page.status_code != 200:
            return
        form = FormValues("/profile/edit/")
        form.feed(page.text)
        form.values.pop("avatar_file", None)
        response = self.post(
            "/profile/edit/",
            data=form.values,
            files={"avatar_file": ("rehearsal.png", tiny_png(), "image/png")},
        )
        path = os.path.join(self.args.static_dir, "images", "avatars", f"{self.args.username}.upload")
        stored = os.path.exists(path) and os.path.getsize(path) > 0
        state = "présent" if stored else "ABSENT"
        detail = f"HTTP {response.status_code}, images/avatars/{self.args.username}.upload {state}"
        name = "Envoi d'un avatar (POST multipart), stocké dans static_pub/images/avatars"
        self.record(name, response.status_code == 302 and stored, detail)

    def check_login_logout(self):
        args = self.args
        login = self.get("/accounts/login/")
        data = {"username": args.username, "password": args.password, "remember_me": "on"}
        response = self.post("/accounts/login/", data=data)
        logged_in = response.status_code == 302 and "sessionid" in self.session.cookies
        self.record("Connexion (POST avec jeton CSRF)", logged_in, f"HTTP {response.status_code}")
        if not logged_in:
            detail = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", login.text))[:200]
            self.record("Diagnostic de la page de connexion", False, detail)
            return
        self.check_avatar_upload()
        suggestions = self.check_get(f"/profile/api/users?prefix=&query={args.username[:5]}", content_type="json")
        if suggestions is not None and suggestions.status_code == 200:
            self.record(
                "API REST (authentifiée) : suggestions d'utilisateurs", bool(suggestions.json()["suggestions"]), ""
            )

        page = self.get("/")
        match = re.search(
            r'action="/accounts/logout/"[^>]*>\s*<input[^>]*name="csrfmiddlewaretoken" value="([^"]+)"', page.text
        )
        self.record("Formulaire de déconnexion (POST + jeton CSRF) dans la page", match is not None, "")
        token = match.group(1) if match else self.session.cookies.get("csrftoken", "")

        self.record("GET /accounts/logout/ refusé (405)", self.get("/accounts/logout/").status_code == 405, "")
        out = self.post("/accounts/logout/", data={"csrfmiddlewaretoken": token})
        self.record("Déconnexion (POST)", out.status_code in (200, 302), f"HTTP {out.status_code}")
        after = self.get("/profile/edit/")
        self.record(
            "Après déconnexion, /profile/edit/ redirige vers la connexion",
            after.status_code == 302,
            f"HTTP {after.status_code}",
        )


def smoke(args):
    smoke_test = Smoke(args)
    ok = smoke_test.run()
    print("| Vérification | Résultat | Détail |")
    print("| --- | --- | --- |")
    for name, passed, detail in smoke_test.results:
        print(f"| {name} | {'OK' if passed else '**ÉCHEC**'} | {detail} |")
    return 0 if ok else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("compare-counts")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--allow-growth", nargs="*", default=[], help="Tables qui peuvent seulement augmenter.")
    p.add_argument("--allow-change", nargs="*", default=[], help="Tables régénérées par les migrations de Django.")
    p.add_argument("--before-label", default="Avant")
    p.add_argument("--after-label", default="Après")
    p.set_defaults(func=compare_counts)

    p = sub.add_parser("migration-times")
    p.add_argument("log")
    p.set_defaults(func=migration_times)

    p = sub.add_parser("smoke")
    p.add_argument("--base-url", required=True)
    p.add_argument("--host", required=True)
    p.add_argument("--username", default="", help="Utilisateur de test (vide : connexion non testée).")
    p.add_argument("--password", default="")
    p.add_argument("--static-dir", required=True)
    p.add_argument("--message-id", default="", help="Identifiant d'un message du board (vide : API non testée).")
    p.add_argument("--post-id", default="", help="Identifiant d'un billet publié (vide : non testé).")
    p.add_argument("--profile-user", default="", help="Nom d'un utilisateur actif (vide : profil non testé).")
    p.set_defaults(func=smoke)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
