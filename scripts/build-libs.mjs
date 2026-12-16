import { cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';

const libraryDirectory = path.resolve('app/commons/static/libs');
const packageDirectory = path.resolve('node_modules');
const copies = [
  ['jquery/dist/jquery.min.js', 'jquery/dist/jquery.js'],
  ['bootstrap-sass/assets/javascripts/bootstrap.js', 'bootstrap/js/bootstrap.js'],
  ['nunjucks/browser/nunjucks-slim.min.js', 'nunjucks/nunjucks-slim.js'],
  ['devbridge-autocomplete/dist/jquery.autocomplete.min.js', 'autocomplete.js'],
  ['bootstrap-autohidingnavbar/dist/jquery.bootstrap-autohidingnavbar.min.js', 'jquery.bootstrap-autohidingnavbar.js'],
  ['@fortawesome/fontawesome-free/css/all.min.css', 'fontawesome/css/all.css'],
];

await rm(libraryDirectory, { recursive: true, force: true });
await mkdir(libraryDirectory, { recursive: true });

for (const [source, destination] of copies) {
  const sourcePath = path.join(packageDirectory, source);
  const destinationPath = path.join(libraryDirectory, destination);
  await mkdir(path.dirname(destinationPath), { recursive: true });
  await cp(sourcePath, destinationPath);
}

for (const [, destination] of copies.filter(([, target]) => /\.(js|css)$/.test(target))) {
  const destinationPath = path.join(libraryDirectory, destination);
  let content = await readFile(destinationPath, 'utf8');
  if (destination === 'bootstrap/js/bootstrap.js') {
    content = content.replace(
      '$.isFunction(this.options.viewport)',
      'typeof this.options.viewport === "function"',
    );
  }
  await writeFile(
    destinationPath,
    content.replace(/(?:\/\/[#@]\s*sourceMappingURL=.*|\/\*[#@]\s*sourceMappingURL=.*?\*\/)/g, ''),
  );
}

// Day.js, its French locale and the plugins used by nunjucks.filters.js, in a single file.
const bundles = [
  ['dayjs.js', [
    'dayjs/dayjs.min.js',
    'dayjs/locale/fr.js',
    'dayjs/plugin/calendar.js',
    'dayjs/plugin/relativeTime.js',
  ]],
];

for (const [destination, sources] of bundles) {
  const parts = await Promise.all(sources.map((source) => readFile(path.join(packageDirectory, source), 'utf8')));
  await writeFile(
    path.join(libraryDirectory, destination),
    parts.map((part) => part.trim()).join(';\n') + '\n',
  );
}

await cp(
  path.join(packageDirectory, '@fortawesome/fontawesome-free/webfonts'),
  path.join(libraryDirectory, 'fontawesome/webfonts'),
  { recursive: true },
);

console.log(`Built libraries in ${path.relative(process.cwd(), libraryDirectory)}`);
