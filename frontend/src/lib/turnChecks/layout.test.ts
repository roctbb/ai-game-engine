import { expect, it } from 'vitest';
import catalog from 'virtual:arena-turn-catalog';
import { controls, initial, layoutIssue, marker, paint, type EditorSchema } from './layout';

it('accepts a rectangular port with a single pilot, a custom layer and numeric capacity', () => {
  const schema: EditorSchema = {
    actors: [{ role: 'pilot', label: 'Лоцман', symbol: 'L' }],
    initial: { players: [[0, 0]], islands: [], fuel: 1 },
    terrain: ['___', '_!_'], fixed: '!',
    layers: [{ key: 'islands', symbol: '+', tiles: '_', label: 'Остров' }],
    fields: [{ key: 'fuel', label: 'Топливо', maxByRole: { pilot: 2 } }],
  };
  const map = initial(schema);
  expect(controls(schema, 'pilot')[0].values).toEqual([0, 1, 2]);
  expect(controls(schema, 'visitor')).toEqual([]);
  expect(paint(map, schema, 'islands', [2, 1])).toBe('');
  expect(marker(map, schema, [2, 1])).toBe('+');
  expect(paint(map, schema, 'actor:0', [1, 1])).not.toBe('');
  expect(paint(map, schema, 'actor:0', [2, 1])).not.toBe('');
  expect(paint(map, schema, 'erase', [2, 1])).toBe('');
  expect(paint(map, schema, 'actor:0', [2, 1])).toBe('');
  expect(marker(map, schema, [2, 1])).toBe('L');
  expect(initial(schema).players).toEqual([[0, 0]]);
});

it('applies each package’s placement, inventory and ownership rules independently', () => {
  const schema = catalog.clients.sleigh_chase_v1.editor!;
  const map = initial(schema);
  expect(layoutIssue(map, schema)).toBe('');
  expect(paint(map, schema, 'erase', [2, 9])).toContain('один подарок');
  expect(paint(map, schema, 'actor:1', [4, 0])).toContain('задней линии');
  expect(paint(map, schema, 'actor:1', [4, 16])).toBe('');
  expect(paint(map, schema, 'actor:0', [4, 2])).toContain('своей стороне');
  map.gifts = 1;
  expect(layoutIssue(map, schema)).toContain('базы');
  expect(paint(map, schema, 'actor:0', [4, 14])).toBe('');
  expect(layoutIssue(map, schema)).toBe('');
  expect(paint(map, schema, 'giftsAt', [3, 9])).toBe('');
  expect(map.giftsAt).toEqual([[3, 9]]);
  expect(map.gifts).toBe(0);
  expect(paint(map, schema, 'blocks', [3, 2])).toBe('');
  expect(paint(map, schema, 'blocks', [4, 2])).toBe('');
  expect(paint(map, schema, 'blocks', [5, 2])).toContain('два блока');
  expect(paint(map, schema, 'blocks', [5, 13])).toBe('');
  expect(marker(map, schema, [4, 2])).toBe('w');
  expect(marker(map, schema, [5, 13])).toBe('W');

  const other = catalog.clients.enchanted_forest_v1.editor!;
  const board = initial(other);
  expect(paint(board, other, 'blocks', [16, 17])).toContain('поляне');
  expect(paint(board, other, 'trees', [2, 2])).toContain('Домики');
  expect(controls(other, 'deer').map(field => field.key)).toEqual(['gifts', 'limit']);
  expect(controls(other, 'grinch')[0].values).toHaveLength(11);
});
