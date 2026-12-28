import { describe, expect, it } from 'vitest';
import { competitionMatchScores, leadingTeams, requiresTieDecision, splitComparisons, tieHint } from './competitionPresentation';
import type { AntiplagiarismWarningDto, CompetitionMatchDto, CompetitionRunItemDto } from './api';
const match: CompetitionMatchDto = { match_id: 'm', round_index: 1, team_ids: ['a', 'b'], status: 'finished', run_ids_by_team: { a: 'r1', b: 'r2' }, scores_by_team: {}, placements_by_team: {}, advanced_team_ids: ['a'], tie_break_reason: null };
const run = (id: string, scores: Record<string, number>): CompetitionRunItemDto => ({ run_id: id, team_id: 'a', status: 'finished', error_message: null, result_payload: { scores } });
describe('archived tournament scores', () => {
  it('recovers scores from the original run after a legacy manual tie decision', () => expect(competitionMatchScores(match, [run('r1', { a: 12, b: 12 })])).toEqual({ a: 12, b: 12 }));
  it('uses the resolved match result before the legacy payload', () => expect(competitionMatchScores({ ...match, scores_by_team: { a: 20 } }, [run('r1', { a: 12, b: 12 })])).toEqual({ a: 20, b: 12 }));
  it('ignores scores from another match or participant', () => expect(competitionMatchScores(match, [run('other', { a: 99 }), run('r1', { foreign: 100 })])).toEqual({}));
});

describe('competition decisions', () => {
  it('distinguishes manual ties from failed runs and completed matches', () => {
    const tie: CompetitionMatchDto = { ...match, status: 'awaiting_tiebreak' };
    expect(requiresTieDecision(tie)).toBe(true);
    expect(requiresTieDecision({ ...tie, tie_break_reason: 'Сбой выполнения матча' })).toBe(false);
    expect(requiresTieDecision(match)).toBe(false);
    expect(tieHint(2, 1, true)).toContain('по одному участнику');
    expect(tieHint(2, 1, false)).not.toContain('Выберите');
    expect(tieHint(1, 2, true)).toContain('Мест в каждом матче — 2');
  });
  it('preselects only leaders ahead of the contested place', () => {
    const tie = { ...match, team_ids: ['a', 'b', 'c'], placements_by_team: { a: 2, b: 1, c: 2 } };
    expect(leadingTeams(tie, 2)).toEqual(['b']);
    expect(leadingTeams(tie, 1)).toEqual([]);
    expect(leadingTeams({ ...tie, placements_by_team: {} }, 2)).toEqual([]);
  });
  it('keeps demo bot comparisons separate, including mixed pairs', () => {
    const pairs = [['a', 'b'], ['a', 'c'], ['b', 'c']].map(([team_a_id, team_b_id]) =>
      ({ team_a_id, team_b_id } as AntiplagiarismWarningDto));
    expect(splitComparisons(pairs, new Set(['c']))).toEqual({ students: [pairs[0]], bots: pairs.slice(1) });
  });
});
