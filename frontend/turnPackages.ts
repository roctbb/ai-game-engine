import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import type { Plugin } from 'vite';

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
    const slug = read('manifest.yaml').match(/^\uFEFF?['"]?id['"]?[ \t]*:[ \t]*['"]?([\w.-]+)['"]?[ \t]*(?:#.*)?$/m)?.[1];
    if (!slug || ids.has(slug)) throw new Error('Invalid tutor game id in ' + dir.name);
    ids.add(slug);
    if (profile?.replay?.previous_logs) nextFrame.push(slug);
    if (!browser) continue;
    const shape = profile?.grid?.shape;
    if (!profile.local_check || !Array.isArray(shape) || shape.length !== 2 ||
      !shape.every((n: number) => Number.isInteger(n) && n > 0 && n <= 128))
      throw new Error('Missing local check or board shape in ' + dir.name);
    const ui = JSON.parse(read('tutor_ui.json'));
    if (ui.editor && !['river', 'forest'].includes(ui.editor))
      throw new Error('Unknown map editor in ' + dir.name);
    clients[slug] = {
      ...ui, shape, grid: profile.grid.name, stateName: profile.state_name ?? 'state',
      empty: profile.grid.empty ?? '.', steps: ui.steps ?? profile.local_check.steps_field,
    };
    games[slug] = {
      engine: read('engine.py'), checks: read('turn_checks.py'), scenarios: read('scenarios.py'),
    };
  }
  return { games, clients, nextFrame };
}

export function turnPackages(root: string): Plugin {
  const { games, clients, nextFrame } = readTurnPackages(root);
  // Keep the large worker payload out of the initial bundle.
  const modules = new Map([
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
