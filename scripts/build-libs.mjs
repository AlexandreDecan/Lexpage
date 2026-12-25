import { cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';

const libraryDirectory = path.resolve('app/commons/static/libs');
const packageDirectory = path.resolve('node_modules');
const copies = [
  ['jquery/dist/jquery.min.js', 'jquery/dist/jquery.js'],
  ['bootstrap/dist/js/bootstrap.bundle.min.js', 'bootstrap/bootstrap.bundle.js'],
  ['nunjucks/browser/nunjucks-slim.min.js', 'nunjucks/nunjucks-slim.js'],
  ['devbridge-autocomplete/dist/jquery.autocomplete.min.js', 'autocomplete.js'],
  ['tributejs/dist/tribute.min.js', 'tribute.js'],
  ['@fortawesome/fontawesome-free/css/all.min.css', 'fontawesome/css/all.css'],
  ['emoji-picker-element-data/fr/cldr-native/data.json', 'emoji-picker/data.json'],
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

// emoji-picker-element and its French translation, in a single module: the URL of an imported file would not have
// the hash that the static files storage adds, and browsers would keep its old version after an update.
const emojiPicker = {};
for (const file of ['database.js', 'picker.js', 'i18n/fr.js']) {
  emojiPicker[file] = await readFile(path.join(packageDirectory, 'emoji-picker-element', file), 'utf8');
}

function replaceOnce(file, search, replacement) {
  const parts = emojiPicker[file].split(search);
  if (parts.length !== 2) {
    throw new Error(`emoji-picker-element/${file}: "${search}" expected once, found ${parts.length - 1} times`);
  }
  emojiPicker[file] = parts.join(replacement);
}

replaceOnce('database.js', 'export { Database as default };', 'return Database;');
replaceOnce('picker.js', "import Database from './database.js';", '');
replaceOnce('i18n/fr.js', 'export default', 'export const i18n =');
await writeFile(
  path.join(libraryDirectory, 'emoji-picker/emoji-picker.js'),
  [
    `const Database = (() => {\n${emojiPicker['database.js']}\n})();`,
    emojiPicker['picker.js'],
    emojiPicker['i18n/fr.js'],
  ].join('\n').replace(/\/\/# sourceMappingURL=.*/g, ''),
);

await cp(
  path.join(packageDirectory, '@fortawesome/fontawesome-free/webfonts'),
  path.join(libraryDirectory, 'fontawesome/webfonts'),
  { recursive: true },
);

console.log(`Built libraries in ${path.relative(process.cwd(), libraryDirectory)}`);
