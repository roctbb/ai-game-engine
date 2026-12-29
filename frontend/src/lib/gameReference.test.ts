import { gameProfile } from './gameProfile';
import { describe, expect, it } from 'vitest';
import { entrySignature, inputExample, formatExample, moveExampleFor } from './gameReference';

describe('game reference', () => {
  it('selects the documented entry in the chosen slot, ignoring helper functions', () => {
    const source = 'def find(field, state, letter):\n    pass\ndef make_move(x, y, field, state):\n    return "stay"';
    expect(entrySignature(source, 'Определите make_move(x, y, field, state)')).toBe('def make_move(x, y, field, state):');
    expect(entrySignature('def make_support(state):', 'make_choice(x, y, map_state), make_support(state)')).toBe('def make_support(state):');
  });
  it('uses the correct view, retains zero values and avoids fake empty state', () => {
    const board = [[0, 1], [1, -2]];
    const positions = { blue: { x: 1, y: 1 }, red: { x: 0, y: 0 } };
    expect(inputExample('def make_move(x, y, board):', { kind: 'gem_race', board, positions }, undefined, gameProfile('gem_race_v1').reference)).toEqual({ x: 0, y: 0, board });
    expect(inputExample('def make_move(state):', {})).toBeNull();
    expect(inputExample('def make_move(x,y,board,score):', { positions, boards: { red: board }, collected: { red: 0 } }, undefined, gameProfile('conveyor_gem_duel_v1').reference))
      .toEqual({ x: 0, y: 0, board, score: 0 });
    expect(formatExample({ board })).toContain('[1,-2]');
  });
  it('demonstrates a legal jump on the displayed map', () => {
    const frame = { position: { x: 0, y: 0 }, board: [[0], [0, 0, 1], [0, -1]] };
    expect(moveExampleFor(frame, gameProfile('knight_coins_v1').reference)).toContain('return (1, 2)');
  });
});
