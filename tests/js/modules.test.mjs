// Cohérence statique des modules ES de web/js : imports résolus, noms importés exportés, aucun oubli d'import,
// aucun retour aux anciennes variables globales. Attrape les erreurs que seul le navigateur révélerait (ReferenceError).
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';

const DIR = new URL('../../web/js/', import.meta.url);
const files = readdirSync(DIR).filter((f) => f.endsWith('.js')).sort();
const sources = Object.fromEntries(files.map((f) => [f, readFileSync(new URL(f, DIR), 'utf8')]));

// Code sans commentaires ni chaînes simples (les gabarits ${...} gardent leur code).
const strip = (code) =>
  code
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/^\s*\/\/.*$/gm, '')
    .replace(/(?<![:'"`])\/\/[^\n]*/g, '')
    .replace(/'(?:\\.|[^'\\\n])*'/g, "''");

const exportsOf = (code) =>
  new Set(
    [...code.matchAll(/^export (?:async )?function (\w+)|^export (?:const|let) ([\w$]+)(?![\w$])/gm)].map((m) => m[1] || m[2]),
  );
const importsOf = (code) =>
  [...code.matchAll(/^import \{([^}]*)\} from '\.\/([\w-]+\.js)';/gm)].map((m) => ({
    names: m[1].split(',').map((x) => x.trim()).filter(Boolean),
    from: m[2],
  }));
const declaredIn = (code) =>
  new Set([...code.matchAll(/^(?:export )?(?:async )?function (\w+)|^(?:export )?(?:const|let) ([\w$]+)(?![\w$])/gm)].map((m) => m[1] || m[2]));

const exported = Object.fromEntries(files.map((f) => [f, exportsOf(sources[f])]));

test('chaque import pointe vers un module existant qui exporte ce nom', () => {
  for (const f of files) {
    for (const { names, from } of importsOf(sources[f])) {
      assert.ok(files.includes(from), `${f} : module introuvable ${from}`);
      for (const n of names) assert.ok(exported[from].has(n), `${f} importe « ${n} » absent de ${from}`);
    }
  }
});

test('aucun nom exporté par un autre module n’est utilisé sans être importé', () => {
  // Faux positifs connus : un paramètre / une clé d'objet qui porte le même nom qu'un export.
  const allowed = { 'components.js': ['selected'], 'groups.js': ['selected'], 'libraries.js': ['selected'], 'follow.js': ['quiet'], 'logic.js': ['stateOf', 'shortOf', 'S'] };
  const owners = {};
  for (const f of files) for (const n of exported[f]) (owners[n] ||= []).push(f);
  for (const f of files) {
    const code = strip(sources[f]);
    const imported = new Set(importsOf(sources[f]).flatMap((i) => i.names));
    const own = declaredIn(sources[f]);
    for (const [name, where] of Object.entries(owners)) {
      if (where.includes(f) || imported.has(name) || own.has(name) || (allowed[f] || []).includes(name)) continue;
      const pattern = name.startsWith('$') ? new RegExp(`(?<![\\w$.])\\${name.length > 1 ? '$\\$' : '$'}\\(`) : new RegExp(`(?<![\\w$.])${name}(?![\\w$])`);
      assert.ok(!pattern.test(code), `${f} utilise « ${name} » (défini dans ${where.join(', ')}) sans l'importer`);
    }
  }
});

test('les anciennes variables globales ne reviennent pas : tout passe par app', () => {
  const former = ['current', 'pendingResume', 'pendingTitle', 'pendingSearch', 'chapterStates', 'stateFilter', 'freshList', 'libRows', 'libLoadedAt'];
  const pattern = new RegExp(`(?<![\\w$.'-])(${former.join('|')})(?![\\w$'-])`);
  for (const f of files) {
    let code = strip(sources[f]);
    if (f === 'state.js') code = code.replace(/export const app = \{[\s\S]*?\n\};/, ''); // définition de l'objet
    const hit = code.match(pattern);
    assert.ok(!hit, `${f} utilise « ${hit && hit[1]} » sans app.`);
  }
});

test('main.js est le seul point d’entrée de index.html et importe toutes les vues', () => {
  const html = readFileSync(new URL('../../web/index.html', import.meta.url), 'utf8');
  assert.match(html, /<script type="module" src="\/js\/main\.js"><\/script>/);
  const reachable = new Set(['main.js']);
  for (const f of reachable) for (const { from } of importsOf(sources[f])) reachable.add(from);
  // login.js est le point d'entrée de login.html, indépendant de l'application.
  const orphans = files.filter((f) => !reachable.has(f) && f !== 'login.js');
  assert.deepEqual(orphans, [], `modules jamais chargés depuis main.js : ${orphans.join(', ')}`);
});

test('aucune dépendance circulaire entre modules ES', () => {
  const deps = Object.fromEntries(files.map((f) => [f, importsOf(sources[f]).map((i) => i.from)]));
  const visited = new Set();
  const visit = (node, stack) => {
    if (stack.includes(node)) {
      const cycle = [...stack.slice(stack.indexOf(node)), node].join(' → ');
      assert.fail(`dépendance circulaire détectée : ${cycle}`);
    }
    if (visited.has(node)) return;
    visited.add(node);
    for (const next of deps[node] || []) visit(next, [...stack, node]);
  };
  for (const f of files) visit(f, []);
});
