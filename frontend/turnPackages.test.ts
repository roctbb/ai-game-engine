import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, it } from 'vitest';
import { readGameProfiles, readTurnPackages } from './turnPackages';

it('publishes Python only on explicit opt-in and discovers new games without a registry', () => {
  const root = mkdtempSync(join(tmpdir(), 'turn-catalog-'));
  try {
    const path = (name: string) => join(root, 'harbor', name);
    mkdirSync(path(''));
    writeFileSync(path('manifest.yaml'), '"id": "harbor_v2" # public\r\n');
    writeFileSync(path('engine.py'), 'public engine');
    writeFileSync(path('turn_checks.py'), 'public cases');
    writeFileSync(path('scenarios.py'), 'public series');
    writeFileSync(path('private.py'), 'never shared');
    writeFileSync(path('tutor.json'), JSON.stringify({
      grid: { name: 'board', shape: [2, 3], empty: '_' }, replay: { previous_logs: true },
      state_name: 'radar',
      local_check: { symbols: '_!', points: [0, 1], steps_field: 'paths', state: { paths: { kind: 'steps' } } },
    }));
    expect(readTurnPackages(root).games).toEqual({});
    expect(readTurnPackages(root).nextFrame).toEqual(['harbor_v2']);
    writeFileSync(path('tutor_ui.json'), JSON.stringify({ names: { '!': 'Маяк' } }));
    const packages = readTurnPackages(root);
    expect(packages.games).toEqual({
      harbor_v2: { engine: 'public engine', checks: 'public cases', scenarios: 'public series' },
    });
    expect(packages.clients.harbor_v2).toEqual({
      grid: 'board', shape: [2, 3], names: { '!': 'Маяк' }, stateName: 'radar', empty: '_', steps: 'paths',
    });
    expect(JSON.stringify(packages)).not.toContain('never shared');
    writeFileSync(path('manifest.yaml'), '{id: "harbor_v2", engine_entrypoint: "private.py"}');
    writeFileSync(path('public_rules.py'), 'public rules');
    writeFileSync(path('tutor_ui.json'), JSON.stringify({ sources: { engine: 'public_rules.py' } }));
    const custom = readTurnPackages(root);
    expect(custom.games.harbor_v2).toMatchObject({ engine: 'public rules' });
    expect(custom.clients.harbor_v2).not.toHaveProperty('sources');
    expect(JSON.stringify(custom)).not.toContain('never shared');
    writeFileSync(join(root, 'outside.py'), 'unrelated package');
    writeFileSync(path('tutor_ui.json'), JSON.stringify({ sources: { engine: '../outside.py' } }));
    expect(() => readTurnPackages(root)).toThrow('outside the game package');
    writeFileSync(path('tutor_ui.json'), JSON.stringify({ editor: 'invalid' }));
    expect(() => readTurnPackages(root)).toThrow('Unknown map editor');
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

it('bundles public profiles and renderer paths without leaking internal runtime settings', () => {
  const root = mkdtempSync(join(tmpdir(), 'profiles-'));
  try {
    const path = (name: string) => join(root, 'sample', name);
    mkdirSync(path('visual'), { recursive: true });
    writeFileSync(path('manifest.yaml'), 'id: freight\nrenderer_entrypoint: "visual/board.html" # explicit\n');
    writeFileSync(path('visual/preview.json'), '{}');
    writeFileSync(path('arena.json'), JSON.stringify({
      training_debug: true, isolated_bots: { slots: 1 }, diagnostics: [{ aliases: ['internal.py'] }],
      ui: { replay: { events: { anchor: 'Якорь' } } },
    }));
    expect(JSON.parse(JSON.stringify(readGameProfiles(root)))).toEqual({ freight: {
      rendererEntry: 'visual/board.html', preview: 'visual/preview.json',
      botLevels: ['hard'], replayDraws: false, replay: { events: { anchor: 'Якорь' } },
    } });
  } finally { rmSync(root, { force: true, recursive: true }); }
});
