import { describe, expect, it } from 'vitest';
import { matchMembers } from './matchReview';

const team = {
  team_id: 'a', run_id: 'r', display_name: 'Лес', captain_user_id: 'u', is_current: true,
  names_by_slot: { p1: 'Аня', p2: 'Олег' },
};
describe('match roster', () => {
  it('uses the recorded character and author of each slot within the selected team', () => {
    const players = [
      { team_id: 'b', slot: 'p1', role: 'elf' },
      { team_id: 'a', slot: 'p2', role: 'elf' },
      { team_id: 'a', slot: 'p1', role: 'deer' },
    ];
    expect(matchMembers(players, team, { elf: 'Эльф', deer: 'Олень' })).toEqual([
      { slot: 'p2', author: 'Олег', hero: 'Эльф' },
      { slot: 'p1', author: 'Аня', hero: 'Олень' },
    ]);
  });
  it('keeps names from the watch context when the replay has no player list', () => {
    expect(matchMembers(null, team, {}).map(m => m.author)).toEqual(['Аня', 'Олег']);
    expect(matchMembers([], { ...team, names_by_slot: undefined }, {})).toEqual([]);
  });
});
