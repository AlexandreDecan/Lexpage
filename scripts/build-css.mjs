import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import autoprefixer from 'autoprefixer';
import postcss from 'postcss';
import * as sass from 'sass';

const cssDirectory = path.resolve('app/commons/static/css');
const bootstrapStylesheets = path.resolve('node_modules/bootstrap-sass/assets/stylesheets');
const themes = [
  'style',
  'style_nowel',
  'style_st_patrick',
  'style_halloween',
];

await mkdir(cssDirectory, { recursive: true });

for (const theme of themes) {
  const source = path.join(cssDirectory, `${theme}.scss`);
  const destination = path.join(cssDirectory, `${theme}.css`);
  const compiled = sass.compile(source, {
    loadPaths: [bootstrapStylesheets],
    quietDeps: true,
    style: 'expanded',
  });
  const prefixed = await postcss([autoprefixer]).process(compiled.css, {
    from: source,
    to: destination,
  });
  await writeFile(destination, prefixed.css);
  console.log(`Built ${path.relative(process.cwd(), destination)}`);
}
