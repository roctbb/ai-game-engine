import { existsSync, readFileSync, readdirSync, realpathSync } from 'node:fs';
import { isAbsolute, join, posix, relative } from 'node:path';
import type { Plugin } from 'vite';
import { parse } from 'yaml';

function manifestOf(source: string) {
  const data = parse(source);
  if (!data || typeof data.id !== 'string' || !data.id.trim()) throw new Error('Invalid game id');
  return data as { id: string; renderer_entrypoint?: string | null };
}

function browserSource(root: string, name: string) {
  // The actual judge can be private. Expose only files selected by the
  // browser descriptor, under stable import names inside the Pyodide worker.
  if (typeof name !== 'string' || !name.endsWith('.py') || isAbsolute(name))
    throw new Error('Invalid browser source');
  const resolved = realpathSync(join(root, name));
  const path = relative(realpathSync(root), resolved);
  if (path.startsWith('..') || isAbsolute(path)) throw new Error('Browser source outside the game package');
  return readFileSync(resolved, 'utf-8');
}

// Only presentation data and public competition rules are bundled. Never ship
// diagnostic aliases, runner settings or Python via this module.
export function readGameProfiles(root: string) {
  const profiles: Record<string, unknown> = Object.create(null);
  if (!existsSync(root)) return profiles;
  for (const dir of readdirSync(root, { withFileTypes: true })) {
    if (!dir.isDirectory()) continue;
    const path = (name: string) => join(root, dir.name, name);
    if (!existsSync(path('manifest.yaml'))) continue;
    const levels = ['easy', 'medium'].filter(level => existsSync(path('bots/' + level + '.py')));
    const { id: slug, renderer_entrypoint: entry } = manifestOf(readFileSync(path('manifest.yaml'), 'utf-8'));
    const preview = entry && posix.join(posix.dirname(entry), 'preview.json');
    if (!slug || Object.hasOwn(profiles, slug)) throw new Error('Invalid game id in ' + dir.name);
    const profile = existsSync(path('arena.json')) ? JSON.parse(readFileSync(path('arena.json'), 'utf-8')) : {};
    profiles[slug] = {
      ...profile.ui, replayDraws: profile.replay_draws === true, drawScore: profile.draw_score,
      botLevels: [...levels, 'hard'],
      rendererEntry: entry || null, preview: preview && existsSync(path(preview)) ? preview : null,
    };
  }
  return profiles;
}

// Only a package with an explicit public browser descriptor may ship Python.
// Never glob all engine files or expose the games directory through the dev server.
export function readTurnPackages(root: string) {
  const games: Record<string, unknown> = Object.create(null);
  const clients: Record<string, unknown> = Object.create(null);
  const nextFrame: string[] = [];
  const ids = new Set<string>();
  if (!existsSync(root)) return { games, clients, nextFrame };
  for (const dir of readdirSync(root, { withFileTypes: true })) {
    if (!dir.isDirectory()) continue;
    const path = (name: string) => join(root, dir.name, name);
    const read = (name: string) => readFileSync(path(name), 'utf-8');
    const browser = existsSync(path('tutor_ui.json'));
    if (!existsSync(path('tutor.json'))) {
      if (browser) throw new Error('Missing tutor.json in ' + dir.name);
      continue;
    }
    let profile;
    try {
      profile = JSON.parse(read('tutor.json'));
    } catch (error) {
      if (browser) throw error;
      continue;
    }
    if (!browser && !profile?.replay?.previous_logs) continue;
    const { id: slug } = manifestOf(read('manifest.yaml'));
    if (!slug || ids.has(slug)) throw new Error('Invalid tutor game id in ' + dir.name);
    ids.add(slug);
    if (profile?.replay?.previous_logs) nextFrame.push(slug);
    if (!browser) continue;
    const shape = profile?.grid?.shape;
    if (!profile.local_check || !Array.isArray(shape) || shape.length !== 2 ||
      !shape.every((n: number) => Number.isInteger(n) && n > 0 && n <= 128))
      throw new Error('Missing local check or board shape in ' + dir.name);
    const { sources = {}, ...ui } = JSON.parse(read('tutor_ui.json'));
    if (ui.editor) {
      if (ui.editor !== 'grid') throw new Error('Unknown map editor in ' + dir.name);
      const editor = JSON.parse(read('map_editor.json'));
      const fits = (lines: string[]) => Array.isArray(lines) && lines.length === shape[1]
        && lines.every(row => typeof row === 'string' && row.length === shape[0]);
      const points = editor.initial?.players;
      if (!fits(editor.terrain) || (editor.zones && !fits(editor.zones))
          || !Array.isArray(points) || !Array.isArray(editor.actors) || editor.actors.length !== points.length
          || !points.every((p: number[]) => Array.isArray(p) && p.length === 2
            && p.every((n, i) => Number.isInteger(n) && n >= 0 && n < shape[i]))
          || !Array.isArray(editor.layers) || !Array.isArray(editor.fields)
          || !editor.layers.every((v: { key: string }) => Array.isArray(editor.initial[v.key]) && v.key !== 'players')
          || !editor.fields.every((v: { key: string }) => Number.isInteger(editor.initial[v.key])))
        throw new Error('Invalid map editor in ' + dir.name);
      ui.editor = editor;
    }
    clients[slug] = {
      ...ui, shape, grid: profile.grid.name, stateName: profile.state_name ?? 'state',
      empty: profile.grid.empty ?? '.', steps: ui.steps ?? profile.local_check.steps_field,
    };
    games[slug] = {
      engine: browserSource(path(''), sources.engine ?? 'engine.py'),
      checks: browserSource(path(''), sources.checks ?? 'turn_checks.py'),
      scenarios: browserSource(path(''), sources.scenarios ?? 'scenarios.py'),
    };
  }
  return { games, clients, nextFrame };
}

export function turnPackages(root: string): Plugin {
  const { games, clients, nextFrame } = readTurnPackages(root);
  // Keep the large worker payload out of the initial bundle.
  const modules = new Map([
    ['virtual:arena-game-profiles', readGameProfiles(root)],
    ['virtual:arena-turn-catalog', { clients, nextFrame }],
    ['virtual:arena-turn-sources', games],
  ]);
  return {
    name: 'arena-turn-packages',
    resolveId(id) {
      if (modules.has(id)) return '\0' + id;
    },
    load(id) {
      if (id.startsWith('\0') && modules.has(id.slice(1)))
        return 'export default ' + JSON.stringify(modules.get(id.slice(1))) + ';';
    },
  };
}
