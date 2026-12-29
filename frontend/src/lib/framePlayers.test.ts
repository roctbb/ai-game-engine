import { it, expect } from 'vitest';
import { framePlayers } from './framePlayers';
import { gameProfile, installProfiles, rendererAsset } from './gameProfile';

const participants = [{ team_id: 'cargo', display_name: 'Полярная звезда' }, { team_id: 'port', display_name: 'Волна' }];

it('uses authoritative scores without assumptions about slot names, team order or score sign', () => {
  const rows = framePlayers({ scores: { port: -10, cargo: 0 } }, participants, 'unbundled');
  expect(rows).toMatchObject([{ team_id: 'port', name: 'Волна', score: -10 }, { name: 'Полярная звезда', score: 0 }]);
  expect(framePlayers({}, [], 'unbundled')).toEqual([]);
});

it('uses a package installed after the build and respects explicitly absent renderer assets', () => {
  expect(rendererAsset('unbundled', 'rendererEntry')).toBeNull();
  installProfiles({ freight: {
    rendererEntry: 'visual/new screen.html', preview: null,
    scoreboard: { entities: 'ships', life: 'range', labels: { distance: 'Путь' } },
  } });
  expect(rendererAsset('freight', 'rendererEntry')).toBe('/renderers/freight/visual/new%20screen.html');
  expect(rendererAsset('freight', 'preview')).toBeNull();
  const rows = framePlayers({
    ships: { starboard: { team_id: 'port', range: 24, distance: 18 } },
    slot_scores: { starboard: 12.5 },
  }, participants, 'freight');
  expect(rows).toMatchObject([{ team_id: 'port', name: 'Волна', score: 12.5, life: 24, distance: 18 }]);
  expect(gameProfile('constructor')).toEqual({});
});
