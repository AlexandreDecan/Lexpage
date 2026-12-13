import contextlib
import importlib.util
import io
import json
import os
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

SCRIPT = Path(settings.BASE_DIR).parent / "deploy" / "prune-static.py"


def load_script():
    spec = importlib.util.spec_from_file_location("prune_static", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def manifest(**paths):
    # Dix entrées de remplissage pour passer le garde-fou sur le nombre de fichiers cités.
    filler = {f"filler/{i}.txt": f"filler/{i}.{i:012x}.txt" for i in range(10)}
    return {"paths": {**filler, **paths}, "version": "1.1"}


class PruneStaticTests(SimpleTestCase):
    def setUp(self):
        self.module = load_script()
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def create(self, *names):
        for name in names:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("contenu")

    def existing(self):
        return sorted(str(path.relative_to(self.root)) for path in self.root.rglob("*") if path.is_file())

    def write_manifest(self, name, data):
        path = self.root.parent / f"{self.root.name}-{name}.json"
        path.write_text(json.dumps(data))
        self.addCleanup(path.unlink)
        return str(path)

    def run_script(self, *manifests, dry_run=False):
        arguments = [str(self.root)]
        for path in manifests:
            arguments += ["--manifest", path]
        if dry_run:
            arguments.append("--dry-run")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.module.main(arguments)
        return output.getvalue()

    def test_removes_only_stale_hashed_files(self):
        current = self.write_manifest("current", manifest(**{"css/style.css": "css/style.aaaaaaaaaaaa.css"}))
        previous = self.write_manifest("previous", manifest(**{"css/style.css": "css/style.bbbbbbbbbbbb.css"}))
        keep = [
            "css/style.css",  # nom d'origine (non haché)
            "css/style.aaaaaaaaaaaa.css",  # manifeste courant
            "css/style.bbbbbbbbbbbb.css",  # manifeste de l'image précédente
            "staticfiles.json",
            "css/orphan.css",  # non haché : jamais supprimé
            "css/notes.0123456789ab.backup.txt",  # le hachage n'est pas le dernier suffixe
            "images/avatars/bob.0123456789ab.png",  # avatar : jamais touché
            "images/avatars/alice.upload",
            "images/avatars/deep/dir/carol.0123456789ab.gif",
        ]
        stale = ["css/style.cccccccccccc.css", "js/app.min.dddddddddddd.js", "noextension.eeeeeeeeeeee"]
        self.create(*keep, *stale, *(name for name in manifest()["paths"].values()))

        output = self.run_script(current, previous)

        self.assertIn(f"Fichiers hachés obsolètes : {len(stale)}", output)
        self.assertEqual(self.existing(), sorted({*keep, *manifest()["paths"].values()}))

    def test_dry_run_removes_nothing(self):
        current = self.write_manifest("current", manifest())
        self.create("css/style.cccccccccccc.css", "images/avatars/bob.0123456789ab.png")
        before = self.existing()

        output = self.run_script(current, dry_run=True)

        self.assertIn("Fichiers hachés obsolètes : 1", output)
        self.assertIn("css/style.cccccccccccc.css", output)
        self.assertIn("rien n'est supprimé", output)
        self.assertEqual(self.existing(), before)

    def test_suspicious_manifest_deletes_nothing(self):
        empty = self.write_manifest("empty", {"paths": {}})
        self.create("css/style.cccccccccccc.css")
        with self.assertRaises(SystemExit) as raised:
            self.run_script(empty)
        self.assertIn("Manifestes suspects", str(raised.exception))
        self.assertEqual(self.existing(), ["css/style.cccccccccccc.css"])

    def test_symlinks_are_ignored(self):
        current = self.write_manifest("current", manifest())
        self.create("target.txt")
        link = self.root / "css" / "link.cccccccccccc.css"
        link.parent.mkdir()
        os.symlink(self.root / "target.txt", link)

        self.run_script(current)

        self.assertTrue(link.is_symlink())

    def test_standard_input_manifest(self):
        current = self.write_manifest("current", manifest(**{"css/style.css": "css/style.aaaaaaaaaaaa.css"}))
        previous = manifest(**{"css/style.css": "css/style.bbbbbbbbbbbb.css"})
        self.create("css/style.aaaaaaaaaaaa.css", "css/style.bbbbbbbbbbbb.css", "css/style.cccccccccccc.css")

        with mock.patch("sys.stdin", io.StringIO(json.dumps(previous))):
            arguments = [str(self.root), "--manifest", current, "--manifest", "-"]
            with contextlib.redirect_stdout(io.StringIO()):
                self.module.main(arguments)

        self.assertEqual(self.existing(), ["css/style.aaaaaaaaaaaa.css", "css/style.bbbbbbbbbbbb.css"])
