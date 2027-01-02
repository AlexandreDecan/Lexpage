import ast
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from commons.tests_settings_production import load_settings_production

ROOT = Path(settings.BASE_DIR).parent
DEPLOY = ROOT / "deploy"
ENV_LINE = re.compile(r"^(?:#\s*)?([A-Z][A-Z0-9_]*)=(.*)$", re.MULTILINE)
ACTIVE_LINE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$", re.MULTILINE)


def variables_read_by(path):
    """Noms des variables d'environnement lues par un module : os.environ.get/[], _required, _required_list, _bool."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            function = node.func
            if isinstance(function, ast.Name) and function.id in {"_required", "_required_list", "_bool"}:
                names.add(node.args[0].value)
            elif (
                isinstance(function, ast.Attribute)
                and function.attr == "get"
                and ast.unparse(function.value).endswith("environ")
            ):
                names.add(node.args[0].value)
        elif isinstance(node, ast.Subscript) and ast.unparse(node.value).endswith("environ"):
            if isinstance(node.slice, ast.Constant):
                names.add(node.slice.value)
    return {name for name in names if isinstance(name, str)}


class EnvExamplesTests(SimpleTestCase):
    def test_files_exist_and_are_not_ignored_by_git(self):
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for name in ("lexpage.env.example", "env.example"):
            self.assertTrue((DEPLOY / name).is_file(), name)
        # Les vrais fichiers du serveur sont ignorés, pas les modèles.
        self.assertIn("deploy/lexpage.env", gitignore)
        self.assertIn("deploy/.env", gitignore)
        for pattern in gitignore:
            self.assertNotIn(pattern.strip("*"), {"lexpage.env.example", "env.example"}, pattern)
            self.assertNotEqual(pattern, "*.example")

    def test_every_variable_read_by_the_settings_is_documented(self):
        example = (DEPLOY / "lexpage.env.example").read_text(encoding="utf-8")
        documented = {name for name, _value in ENV_LINE.findall(example)}
        read = variables_read_by(ROOT / "app" / "settings_production.py") | variables_read_by(
            ROOT / "app" / "settings_common.py"
        )
        # Garde-fou : l'analyse doit bien trouver les variables connues.
        self.assertGreaterEqual(len(read), 20, sorted(read))
        for name in (
            "DJANGO_SECRET_KEY",
            "RECAPTCHA_PRIVATE_KEY",
            "POSTGRES_PASSWORD",
            "REDIS_LOCATION",
            "EMAIL_USE_SSL",
        ):
            self.assertIn(name, read)
        self.assertEqual(
            sorted(read - documented), [], "variable lue par les réglages mais absente de lexpage.env.example"
        )
        # Variables de l'image (Dockerfile), lues par gunicorn et non par Python.
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        for name in re.findall(r"\$\{(GUNICORN_[A-Z_]+|PORT)\}", dockerfile):
            self.assertIn(name, documented)

    def test_nothing_unknown_is_documented(self):
        example = (DEPLOY / "lexpage.env.example").read_text(encoding="utf-8")
        documented = {name for name, _value in ENV_LINE.findall(example)}
        known = (
            variables_read_by(ROOT / "app" / "settings_production.py")
            | variables_read_by(ROOT / "app" / "settings_common.py")
            | {"GUNICORN_WORKERS", "GUNICORN_TIMEOUT", "PORT"}
        )
        self.assertEqual(sorted(documented - known), [])

    def test_active_lines_are_a_valid_configuration_with_fake_values(self):
        example = (DEPLOY / "lexpage.env.example").read_text(encoding="utf-8")
        environment = dict(ACTIVE_LINE.findall(example))
        for name in (
            "DJANGO_SECRET_KEY",
            "DJANGO_ALLOWED_HOSTS",
            "DJANGO_CSRF_TRUSTED_ORIGINS",
            "RECAPTCHA_PUBLIC_KEY",
            "RECAPTCHA_PRIVATE_KEY",
        ):
            self.assertIn(name, environment)
        for name, value in environment.items():
            self.assertEqual(value, value.strip(), name)
            self.assertNotRegex(value, r"""['"\s#]""", f"{name} : pas de guillemets, d'espaces ni de commentaire")
        for name in ("DJANGO_SECRET_KEY", "RECAPTCHA_PUBLIC_KEY", "RECAPTCHA_PRIVATE_KEY", "POSTGRES_PASSWORD"):
            self.assertTrue(environment[name].startswith("CHANGE_ME"), f"{name} doit être une valeur factice")
        module = load_settings_production(environment)
        self.assertEqual(module.ALLOWED_HOSTS, ["www.example.org"])
        self.assertEqual(module.CSRF_TRUSTED_ORIGINS, ["https://www.example.org"])
        self.assertFalse(module.ANALYTICS)
        self.assertEqual(module.DATABASES["default"]["HOST"], "db")
        self.assertEqual(module.CACHES["default"]["LOCATION"], "redis://redis:6379")

    def test_optional_lines_are_valid_when_uncommented(self):
        example = (DEPLOY / "lexpage.env.example").read_text(encoding="utf-8")
        environment = dict(ACTIVE_LINE.findall(example))
        # Toutes les lignes facultatives décommentées, sauf EMAIL_USE_TLS (exclusif avec EMAIL_USE_SSL).
        for name, value in ENV_LINE.findall(example):
            if name not in environment and name != "EMAIL_USE_TLS" and "<" not in value:
                environment[name] = value
        environment["DJANGO_ADMINS"] = "Admin <admin@example.org>"
        module = load_settings_production(environment)
        self.assertEqual(module.ADMINS, [("Admin", "admin@example.org")])
        self.assertEqual(module.EMAIL_HOST, "smtp.example.org")

    def test_every_server_setting_is_documented_in_env_example(self):
        example = (DEPLOY / "env.example").read_text(encoding="utf-8")
        documented = {name for name, _value in ENV_LINE.findall(example)}
        used = set()
        for path in [*DEPLOY.glob("*.sh"), DEPLOY / "compose.prod.yaml"]:
            used |= set(re.findall(r"\bLEXPAGE_[A-Z_]+\b", path.read_text(encoding="utf-8")))
        used.discard("LEXPAGE_IMAGE")  # positionnée par update.sh, jamais par l'administrateur
        self.assertEqual(sorted(used - documented), [])
        self.assertEqual(sorted(documented - used), [])
        # Les valeurs par défaut du modèle sont celles de compose.prod.yaml.
        compose = (DEPLOY / "compose.prod.yaml").read_text(encoding="utf-8")
        self.assertIn("${LEXPAGE_PG_IMAGE:-docker.io/library/postgres:19}", compose)
        self.assertIn("LEXPAGE_PG_IMAGE=docker.io/library/postgres:19", example)

    def test_development_and_production_use_the_same_postgresql(self):
        # PostgreSQL de développement (compose.yaml) et de production (service db) : même image.
        development = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        production = (DEPLOY / "compose.prod.yaml").read_text(encoding="utf-8")
        image = re.search(r"\$\{LEXPAGE_PG_IMAGE:-([^}]+)\}", production).group(1)
        self.assertIn(f"image: {image}\n", development)
