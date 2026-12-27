import { describe, expect, it } from 'vitest';
import type { CompetitionMatchDto, LineupRules, PersonalLineup } from './api';
import { availablePrograms, opponentHistory } from './lineups';

const rules: LineupRules = {
  slots: ['a', 'b', 'c'],
  titles: { deer: 'Олень', elf: 'Эльф', grinch: 'Гринч' },
  limits: { grinch: 2 },
  duration_ms: 20_000,
  initiative: 'Бонус',
};
const mine: PersonalLineup = {
  team_id: 'our', match_id: 'next', slot: 'a',
  programs: { deer: 3, grinch: 1 },
  choices: { a: 'deer', b: 'grinch', c: 'grinch' },
  confirmed: [],
  remaining_ms: 18_000,
  paused: false,
  sealed: false,
};
function game(match_id: string, scores: Record<string, number>): CompetitionMatchDto {
  return {
    match_id, round_index: 1, team_ids: Object.keys(scores), status: 'finished',
    scores_by_team: scores, run_ids_by_team: {}, placements_by_team: { rival: 2 },
    advanced_team_ids: [], tie_break_reason: null,
    selection: {
      characters: { rival: { c: 'deer', b: 'grinch', a: 'elf' } },
      ready_counts: {}, initiative_team_id: null,
    },
  };
}

describe('closed selection', () => {
  it('checks published versions and the roles already taken by teammates', () => {
    const choices = availablePrograms(rules, mine);
    expect(choices.map((p) => p.blocked)).toEqual(['', 'Нет программы', 'Лимит в команде']);
    expect(choices[0].revision).toBe(3);
    const teammate = availablePrograms(rules, { ...mine, slot: 'b' });
    expect(teammate[2].blocked).toBe('');
  });

  it('shows previous results newest first, including games we missed, and preserves zero scores', () => {
    const matches = [
      game('before', { rival: 56, our: 0 }),
      { ...game('void', { rival: 42 }), selection: null },
      { ...game('pending', { rival: 37 }), status: 'running' as const },
      game('bye', { rival: 82 }),
      game('next', { rival: 500, our: 42 }),
      game('future', { rival: 54 }),
    ];
    expect(opponentHistory(matches, 'next', rules, 'our', 'rival')).toEqual([
      { number: 4, place: 2, theirScore: 82, ourScore: null, roles: 'Эльф · Гринч · Олень' },
      { number: 1, place: 2, theirScore: 56, ourScore: 0, roles: 'Эльф · Гринч · Олень' },
    ]);
    for (const current of ['before', 'missing']) {
      expect(opponentHistory(matches, current, rules, 'our', 'rival')).toEqual([]);
    }
    expect(opponentHistory(matches, 'next', rules, 'our', 'another')).toEqual([]);
  });
});
