import { watch } from 'node:fs';
import { spawn } from 'node:child_process';

let buildProcess;
let rebuildRequested = false;
let debounceTimer;

function build() {
  if (buildProcess) {
    rebuildRequested = true;
    return;
  }

  buildProcess = spawn('npm', ['run', 'build'], { stdio: 'inherit' });
  buildProcess.on('exit', (code) => {
    buildProcess = null;
    if (code !== 0) {
      process.exitCode = code ?? 1;
    }
    if (rebuildRequested) {
      rebuildRequested = false;
      build();
    }
  });
}

watch('app', { recursive: true }, (_, filename) => {
  if (!filename || !(filename.endsWith('.scss') || filename.includes('/js_templates/'))) {
    return;
  }

  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(build, 100);
});

console.log('Watching Sass and Nunjucks sources');
build();
