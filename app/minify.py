from django.contrib.staticfiles.storage import StaticFilesStorage
from django.contrib.staticfiles.storage import ManifestStaticFilesStorage
from django.core.files.base import ContentFile
from django.conf import settings
from django.utils.deconstruct import deconstructible

from rjsmin import jsmin
from rcssmin import cssmin


@deconstructible
class MinifyStatic(StaticFilesStorage):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._ignored_prefixes = getattr(settings, 'MINIFY_IGNORED_PATHS', [])

    def minify_enabled(self, kind):
        return getattr(settings, 'MINIFY_%s' % kind.upper(), False)

    def minify(self, name, content):
        if not name or any(name.startswith(prefix) for prefix in self._ignored_prefixes):
            return content

        if name.endswith('.js') and not name.endswith('.min.js') and self.minify_enabled('js'):
            func = jsmin
        elif name.endswith('.css') and not name.endswith('.min.css') and self.minify_enabled('css'):
            func = cssmin
        else:
            return content

        return func(content.decode()).encode()

    def _save(self, name, original_file):
        content = original_file.read()
        file = ContentFile(self.minify(name, content))
        return super()._save(name, file)


@deconstructible
class MinifyManifestStaticFilesStorage(MinifyStatic, ManifestStaticFilesStorage):
    manifest_strict = False

    def file_hash(self, name, content=None):
        if content is not None:
            content_value = content.read()
            content.seek(0)
            content = ContentFile(self.minify(name, content_value))
        return super().file_hash(name, content)
