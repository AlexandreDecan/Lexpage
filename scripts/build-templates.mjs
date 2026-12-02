import { readdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import nunjucks from 'nunjucks';

const appDirectory = path.resolve('app');
const destination = path.resolve('app/commons/static/js/nunjucks.templates.js');
const apps = await readdir(appDirectory, { withFileTypes: true });
const templates = [];

for (const app of apps.filter((entry) => entry.isDirectory())) {
  const templateDirectory = path.join(appDirectory, app.name, 'js_templates');
  let entries;

  try {
    entries = await readdir(templateDirectory, { withFileTypes: true });
  } catch (error) {
    if (error.code === 'ENOENT') {
      continue;
    }
    throw error;
  }

  for (const entry of entries.filter((item) => item.isFile()).sort((a, b) => a.name.localeCompare(b.name))) {
    templates.push({
      filename: path.join(templateDirectory, entry.name),
      name: `${app.name}/${entry.name}`,
    });
  }
}

templates.sort((a, b) => a.name.localeCompare(b.name));
const output = templates
  .map(({ filename, name }) => nunjucks.precompile(filename, { name }))
  .join('\n');

await writeFile(destination, output);
console.log(`Built ${path.relative(process.cwd(), destination)} (${templates.length} templates)`);
