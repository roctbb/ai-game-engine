import { describe, expect, it } from 'vitest';
import type { CompetitionDto, CompetitionMatchDto, HostedShow } from './api';
import { teamTournaments } from './teamLobby';
import { acceptsUpdate, elapsedMs, matchCount, pointsLabel, remainingTime, scoreGap, sharedVictory, showView } from './competitionShow';

function makeMatch(id: string, ids: string[]): CompetitionMatchDto {
  return {
    match_id: id,
    round_index: 1,
    team_ids: ids,
    status: 'running',
    scores_by_team: {},
    placements_by_team: {},
    advanced_team_ids: [],
    run_ids_by_team: {},
    tie_break_reason: null,
  };
}

function fixture() {
  const members = ['a', 'b', 'c', 'd', 'e'];
  const matches = members.map((_, i) =>
    makeMatch(
      String(i),
      members.filter((_, n) => n !== i),
    ),
  );
  const show: HostedShow = {
    phase: 'lineup',
    round_index: 1,
    match_id: '0',
    revision: 3,
    speed: 1,
    frame_ms: 500,
    duration_ms: null,
    frame_count: 7,
    member_names: { a: ['Катя', 'Егор'] },
    points_by_team: {},
    previous_ranks: {},
    started_at: '2026-01-01T10:00:00Z',
    paused_at: null,
  };
  const cup: CompetitionDto = {
    competition_id: 'test',
    lobby_id: null,
    game_id: 'game',
    game_version_id: 'version',
    format: 'balanced_series',
    presentation_mode: 'hosted',
    title: 'Кубок',
    tie_break_policy: 'shared_advancement',
    code_policy: 'locked_on_start',
    status: 'running',
    current_round_index: 1,
    min_match_size: 2,
    match_size: 4,
    advancement_top_k: 1,
    last_scheduled_run_ids: [],
    entrants: [],
    winner_team_ids: [],
    pending_reason: null,
    participant_names: { a: 'Звёзды' },
    rounds: [{ round_index: 1, status: 'running', matches }],
  };
  return { cup, matches, show };
}

describe('Показ турнира', () => {
  it('сохраняет эмблемы и состав, когда команда пропускает матч', () => {
    const { cup, show } = fixture();
    const first = showView(cup, show)!;
    const second = showView(cup, { ...show, match_id: '1' })!;
    expect(first.intro).toBe('5 команд · 5 матчей · по 4 команды в матче');
    expect(first.idle).toEqual(['a']);
    expect(second.idle).toEqual(['b']);
    expect(second.name('a')).toBe('Звёзды');
    expect(first.members('a')).toEqual(['Катя', 'Егор']);
    expect(first.color('a')).toBe(second.color('a'));
    expect(first.badge('a')).toBe(second.badge('a'));
    expect(first.scheduled('a')).toBe(4);
    expect(showView(cup, { ...show, match_id: 'absent' })).toBeNull();
  });

  it('различает турниры с одинаковыми названиями и показывает только матчи команды', () => {
    const { cup } = fixture();
    cup.created_at = '2026-12-20T08:20:00Z';
    cup.status = 'finished';
    cup.standings = [{ team_id: 'a', rank: 2, score: 144, points: 6, played: 4 }];
    const next = { ...cup, competition_id: 'next', created_at: '2026-12-24T08:20:00Z', status: 'running' as const };
    const result = teamTournaments([next, cup], 'a');
    expect(result.map((t) => t.id)).toEqual(['next', 'test']);
    expect(result.map((t) => t.result)).toEqual(['Идёт турнир', '2-е место']);
    expect(result[0].date).not.toBe(result[1].date);
    expect(result[0].matches.map((m) => m.title)).toEqual(['Матч 2', 'Матч 3', 'Матч 4', 'Матч 5']);
    expect(teamTournaments([next, cup], 'absent')).toEqual([]);
  });

  it('даёт ссылку на общий показ только для текущей встречи, затем открывает повтор', () => {
    const { cup, show, matches } = fixture();
    cup.hosted_show = show;
    cup.presentation_mode = 'hosted';
    const current = () => teamTournaments([cup], 'b')[0].matches[0];
    const pending = teamTournaments([cup], 'a')[0].matches[0];
    expect(current().showId).toBe(cup.competition_id);
    expect(current().runId).toBeUndefined();
    expect(pending.showId).toBeUndefined();
    expect(pending.status).toBe('Ожидает показа');
    show.paused_at = show.started_at;
    expect(current().status).toBe('Показ на паузе');
    matches[0].status = 'finished';
    matches[0].run_ids_by_team = { b: 'r' };
    expect(current().showId).toBeUndefined();
    expect(current().runId).toBe('r');
  });

  it('показывает общее первое место и не придумывает движение в первой игре', () => {
    const { cup, matches, show } = fixture();
    Object.assign(matches[0], {
      status: 'finished',
      scores_by_team: { b: 4, c: 4, d: 2, e: 1 },
      placements_by_team: { b: 1, c: 1, d: 3, e: 4 },
    });
    cup.standings = [
      { team_id: 'b', points: 6.5, rank: 1, played: 4, score: 124 },
      { team_id: 'c', points: 6.5, rank: 1, played: 4, score: 124 },
      { team_id: 'd', points: 1, rank: 3, played: 1, score: 2 },
    ];
    cup.status = 'completed';
    cup.winner_team_ids = ['b', 'c'];
    show.points_by_team = { b: 2.5, c: 2.5, d: 1, e: 0 };
    show.previous_ranks = { b: 3, c: 2, d: 5 };
    const view = showView(cup, show)!;
    expect(view.leaders).toEqual(['b', 'c']);
    expect(view.movement('b')).toBe(2);
    expect(view.movement('d')).toBe(0);
    expect(view.medals.map((m) => m.rank)).toEqual([1, 1, 3]);
    expect(view.tieNote).toBe('');
    expect(pointsLabel(2.5)).toBe('2,5 очка');
    expect(pointsLabel(11)).toBe('11 очков');
    expect(matchCount(21)).toBe('21 матч');
  });

  it('не включает автоматический проход в число матчей и учитывает переигровку', () => {
    const { cup, show } = fixture();
    cup.format = 'single_elimination';
    const bye = makeMatch('bye', ['a']);
    bye.status = 'auto_advanced';
    bye.advanced_team_ids = ['a'];
    const first = makeMatch('0', ['b', 'c']);
    const second = makeMatch('1', ['c', 'b']);
    first.status = 'finished';
    first.replay_match_id = '1';
    second.replay_of_match_id = '0';
    second.attempt_number = 2;
    cup.rounds[0].matches = [bye, first, second];
    const v = showView(cup, { ...show, match_id: '1' })!;
    expect(v.title).toBe('Матч 2 из 2');
    expect(v.played).toBe(1);
    expect(v.idle).toEqual(['a']);
    expect(v.lineupMeta).toContain('Переигровка 1');
    expect(v.elimination.find((row) => row.id === 'a')?.status).toBe('Без матча');
  });

  it('держит паузу по времени сервера и отбрасывает запоздалые обновления', () => {
    const { show } = fixture();
    const paused = { ...show, paused_at: '2026-01-01T10:00:03Z' };
    expect(elapsedMs(paused, Date.parse('2026-01-01T11:00:00Z'))).toBe(3000);
    expect(acceptsUpdate(paused, { round_index: 1, revision: 2 })).toBe(false);
    expect(acceptsUpdate(paused, { round_index: 1, revision: 3 })).toBe(true);
    expect(acceptsUpdate(paused, { round_index: 2, revision: 1 })).toBe(true);
    expect(acceptsUpdate({ ...show, round_index: 2 }, { round_index: 1, revision: 100 })).toBe(false);
  });
});

describe('show captions', () => {
  it('uses the server duration and rounds the remaining time up to a second', () => {
    expect(remainingTime(61500, 501)).toBe('1:01');
    expect(remainingTime(61000, 1000)).toBe('1:00');
    expect(remainingTime(35000, 34500)).toBe('0:01');
    expect(remainingTime(35000, 36000)).toBe('0:00');
  });
  it('labels score differences separately from standings points and names joint winners', () => {
    expect(scoreGap(21)).toBe('21 балл');
    expect(scoreGap(11)).toBe('11 баллов');
    expect(scoreGap(1.5)).toBe('1,5 балла');
    expect(sharedVictory(3, true)).toBe('Три команды разделили первое место');
    expect(sharedVictory(4, false)).toContain('4 участника');
  });
});
