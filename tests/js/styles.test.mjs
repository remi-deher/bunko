// Garde-fous de l'interface : les espacements viennent de l'échelle de valeurs (frontend/src/styles/tokens.css),
// et chaque composant de base est exporté par l'index commun. Sans navigateur ni dépendance.
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const SRC = fileURLToPath(new URL('../../frontend/src/', import.meta.url));
const walk = dir => readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]);
const files = walk(SRC);
const rel = f => f.slice(SRC.length);

test('margin, padding et gap n’utilisent que l’échelle --space-* (hors 0, 1px et 2px)', () => {
  const bad = [];
  for (const f of files.filter(f => f.endsWith('.css') && !f.endsWith('tokens.css'))) {
    const css = readFileSync(f, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
    for (const m of css.matchAll(/(?:^|[{;\s])((?:margin|padding|gap|row-gap|column-gap)[a-z-]*)\s*:\s*([^;}]+)/g)) {
      const px = (m[2].match(/-?\d*\.?\d+px/g) || []).filter(v => !['0px', '1px', '2px', '-1px', '-2px'].includes(v));
      if (px.length) bad.push(`${rel(f)} : ${m[1]}: ${m[2].trim()}`);
    }
  }
  assert.deepEqual(bad, [], 'valeurs à remplacer par une variable --space-* :\n' + bad.join('\n'));
});

test('chaque composant de components/ui est exporté par son index', () => {
  const dir = join(SRC, 'components/ui'), index = readFileSync(join(dir, 'index.js'), 'utf8');
  const components = readdirSync(dir).filter(f => f.endsWith('.jsx'));
  for (const c of components) assert.match(index, new RegExp(`from '\\./${c.replace('.', '\\.')}'`), `${c} absent de components/ui/index.js`);
});

test('les fonctionnalités n’importent les composants de base que par l’index', () => {
  const bad = files.filter(f => f.includes('/features/') && /from '\.\.\/\.\.\/components\/ui\/(?!index\.js')/.test(readFileSync(f, 'utf8')));
  assert.deepEqual(bad.map(rel), []);
});
