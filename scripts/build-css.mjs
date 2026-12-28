import { glob, writeFile } from 'node:fs/promises';
import path from 'node:path';
import autoprefixer from 'autoprefixer';
import postcss from 'postcss';
import * as sass from 'sass';

const cssDirectory = path.resolve('app/commons/static/css');

// One theme per style*.scss file.
for await (const file of glob('style*.scss', { cwd: cssDirectory })) {
  const source = path.join(cssDirectory, file);
  const destination = source.replace(/\.scss$/, '.css');
  const compiled = sass.compile(source, {
    // Bootstrap is imported as "bootstrap/scss/...".
    loadPaths: [path.resolve('node_modules')],
    quietDeps: true,
    // Bootstrap 5.3 cannot be loaded with @use: its themes still rely on @import.
    silenceDeprecations: ['import'],
    style: 'compressed',
  });
  const prefixed = await postcss([autoprefixer]).process(compiled.css, {
    from: source,
    to: destination,
  });
  await writeFile(destination, prefixed.css);
  console.log(`Built ${path.relative(process.cwd(), destination)}`);
}
