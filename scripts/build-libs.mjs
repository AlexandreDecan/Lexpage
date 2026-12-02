import { cp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

const libraryDirectory = path.resolve('app/commons/static/libs');
const packageDirectory = path.resolve('node_modules');
const copies = [
  ['jquery/dist/jquery.min.js', 'jquery/dist/jquery.js'],
  ['bootstrap-sass/assets/javascripts/bootstrap.js', 'bootstrap/js/bootstrap.js'],
  ['lodash/lodash.min.js', 'lodash.js'],
  ['moment/min/moment.min.js', 'moment/moment.js'],
  ['moment/locale/fr.js', 'moment/moment.fr.js'],
  ['moment-datepicker/moment-datepicker/moment-datepicker.js', 'moment/moment-datepicker.js'],
  ['moment-datepicker/moment-datepicker/moment-datepicker.min.css', 'moment/datepicker.css'],
  ['nunjucks/browser/nunjucks-slim.min.js', 'nunjucks/nunjucks-slim.js'],
  ['devbridge-autocomplete/dist/jquery.autocomplete.min.js', 'autocomplete.js'],
  ['bootstrap-autohidingnavbar/dist/jquery.bootstrap-autohidingnavbar.min.js', 'jquery.bootstrap-autohidingnavbar.js'],
  ['font-awesome/css/font-awesome.css', 'font-awesome/css/font-awesome.css'],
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
  } else if (destination === 'moment/moment-datepicker.js') {
    content = content.replace(/\.change\(\)/g, ".trigger('change')");
  }
  await writeFile(
    destinationPath,
    content.replace(/(?:\/\/[#@]\s*sourceMappingURL=.*|\/\*[#@]\s*sourceMappingURL=.*?\*\/)/g, ''),
  );
}

await cp(
  path.join(packageDirectory, 'font-awesome/fonts'),
  path.join(libraryDirectory, 'font-awesome/fonts'),
  { recursive: true },
);

const modernizr = spawnSync(process.execPath, [
  path.join(packageDirectory, 'modernizr/bin/modernizr'),
  '--config',
  'scripts/modernizr.json',
  '--dest',
  path.join(libraryDirectory, 'modernizr.js'),
], { stdio: 'inherit' });

if (modernizr.error) {
  throw modernizr.error;
}
if (modernizr.status !== 0) {
  throw new Error(`Modernizr build failed with exit code ${modernizr.status}`);
}

console.log(`Built libraries in ${path.relative(process.cwd(), libraryDirectory)}`);
