import { describe, it, expect } from 'vitest';
import type { CompetitionDto, CompetitionMatchDto, LobbyDto, LobbyMatchGroupDto } from './api';
import {
  activePosition,
  programVersion,
  versionLabel,
  publishLabel,
  readiness,
  firstRoundMatches, seriesEstimate,
  fullRoles,
  templateSlot,
  draftKey,
  rosterPlayers,
  teamTournaments,
  statusText,
  tournamentTeams,
  trainingMatches,
  type Roster,
  type Team,
} from './teamLobby';

it('matches a starter to the chosen character even if the player occupies another seat', () => {
  const slots = ['p1', 'p2', 'p3'];
  const roles = ['elf', 'gunner', 'snowman'];
  for (const slot of slots) {
    roles.forEach((character, i) => {
      expect(templateSlot({ slot, character }, slots, roles)).toBe(slots[i]);
    });
  }
  const p = { slot: 'p3', character: 'elf' };
  expect(templateSlot(p, slots, ['elf', 'elf', 'other'])).toBe('p3');
  expect(templateSlot(p, slots, [])).toBe('p3');
  expect(templateSlot(undefined, slots, roles)).toBe('');
});

const team: Team = {
  id: 'a',
  name: 'Кометы',
  captain: 'a1',
  ready: true,
  bot: false,
  training_only: false,
  queued: false,
};
const lab = { ...team, id: 'b', captain: 'staff', training_only: true };
const demo = { ...team, id: 'c', captain: 'bot', bot: true };
const roster: Roster = {
  me: 'staff',
  staff: true,
  size: 3,
  bounds: [2, 4],
  locked: false,
  teams: [demo, lab, team],
  invites: {},
  types: [],
  members: {
    a2: { name: 'Оля', team_id: 'a', slot: 'p2', character: 'elf' },
    a1: { name: 'Ира', team_id: 'a', slot: 'p1', character: 'deer' },
    free: { name: 'Аня' },
    staff: {
      name: 'Учитель',
      team_id: 'b',
      positions: {
        p1: { slot: 'p1', character: 'elf', code: 'first' },
        p3: { slot: 'p3', character: 'grinch' },
        p2: { slot: 'p2', character: 'elf', code: 'second' },
      },
    },
  },
};
const slots = ['p1', 'p2', 'p3'];
const lineup = ['deer', 'elf', 'grinch'];

describe('командное лобби', () => {
  it('учитывает лимит роли у союзников, исключая собственное место и запасные программы', () => {
    const types = [
      { key: 'elf', title: 'Эльф', description: '', maximum: 1 },
      { key: 'grinch', title: 'Гринч', description: '', maximum: 2 },
      { key: 'deer', title: 'Олень', description: '' },
    ];
    const players = rosterPlayers(team, roster, slots, lineup);
    expect(fullRoles(types, players, 'p1').get('elf')?.map(p => p.name)).toEqual(['Оля']);
    expect(fullRoles(types, players, 'p2').size).toBe(0);
    const pair = players.map(p => ({ ...p, character: 'grinch' }));
    expect(fullRoles(types, pair, 'p1').size).toBe(0);
    expect(fullRoles(types, pair, 'p3').get('grinch')?.map(p => p.name)).toEqual(['Ира', 'Оля']);
    expect(fullRoles(types, rosterPlayers(lab, roster, slots, lineup), 'p1').get('elf')?.[0].slot).toBe('p2');
  });
  it('открывает личный запасной черновик, сохраняя основного героя и его код', () => {
    const elf = { slot: 'p1', character: 'elf', code: 'other', published: 2, revision: 3 };
    const author = { ...roster.members.a1, code: 'main', reserves: { elf } };
    const data = { ...roster, me: 'a1', members: { ...roster.members, a1: author } };
    expect(activePosition(data, '', 'elf')).toEqual(elf);
    expect(draftKey('room', data, elf)).toBe('arena:draft:room:a1:elf');
    expect(activePosition(data, '', 'missing')).toEqual(author);
    expect(activePosition(data, '')?.code).toBe('main');
  });

  it('разделяет черновики капитана по местам и сохраняет личное место участника', () => {
    const extra = {
      slot: 'p3', character: 'deer', code: 'third',
      reserves: { elf: { slot: 'p3', character: 'elf', code: 'third reserve' } },
    };
    const author = { ...roster.members.a1, code: 'first', covers: { p3: extra } };
    const data = { ...roster, me: 'a1', members: { ...roster.members, a1: author } };
    const players = rosterPlayers(team, data, slots, lineup);
    expect(players.map(p => p.uid)).toEqual(['a1', 'a2', 'a1']);
    expect(players.filter(p => !p.covered)).toHaveLength(2);
    expect(players[2].seatNumber).toBe(3);
    const roles = [{ key: 'deer', title: 'Олень', description: '', maximum: 1 }];
    const holder = fullRoles(roles, players, 'p1').get('deer')?.[0];
    expect(holder).toMatchObject({ name: 'Ира', slot: 'p3', covered: true });
    expect(activePosition(data, 'p3')?.code).toBe('third');
    expect(activePosition(data, 'p3', 'elf')?.code).toBe('third reserve');
    expect(activePosition(data, 'p2')?.code).toBe('first');
    expect(draftKey('room', data, author)).toBe('arena:draft:room:a1:deer');
    expect(draftKey('room', data, extra)).not.toBe(draftKey('room', data, author));
    expect(activePosition({ ...roster, me: 'a1' }, 'p3')?.slot).toBe('p1');
  });

  it('показывает игроков в порядке мест, отдельно от свободных игроков и ботов', () => {
    expect(rosterPlayers(team, roster, slots, lineup).map((m) => m.name)).toEqual(['Ира', 'Оля']);
    expect(rosterPlayers(lab, roster, slots, lineup).map((m) => m.slot)).toEqual(slots);
    expect(rosterPlayers(demo, roster, slots, lineup).map((m) => m.character)).toEqual(lineup);
    expect(tournamentTeams(roster.teams)).toEqual([team]);
  });
  it('различает два черновика для одной роли у преподавателя и сохраняет ключ ученика', () => {
    const first = activePosition(roster, 'p1')!;
    const second = activePosition(roster, 'p2')!;
    expect(first.code).toBe('first');
    expect(second.code).toBe('second');
    expect(draftKey('room', roster, first)).not.toBe(draftKey('room', roster, second));
    const student = { ...roster, me: 'a2', staff: false };
    expect(draftKey('room', student, activePosition(student, 'p1')!)).toBe('arena:draft:room:a2:elf');
  });
  it('отличает текущий матч от ожидания соперника и готовности', () => {
    const queued = { ...team, queued: true };
    const lobby = { playing_team_ids: ['a'] } as LobbyDto;
    expect(statusText(queued, lobby, 3, 3)).toBe('В матче');
    lobby.playing_team_ids = [];
    expect(statusText(queued, lobby, 3, 3)).toBe('В очереди');
    expect(statusText(team, lobby, 3, 3)).toBe('Готовы');
  });
  it('выбирает нужную запись и скрывает счёт до конца тренировки', () => {
    const group: LobbyMatchGroupDto = {
      kind: 'duel',
      group_id: 'g',
      batch_id: 'batch',
      team_ids: ['a', 'b'],
      run_ids: ['first', 'second'],
      status: 'replay',
      started_at: null,
      finished_at: null,
      replay_frame_count: 241,
      replay_frame_index: 6,
      winner_team_ids: [],
      scores_by_team: { a: 42, b: 84 },
    };
    const name = (id: string) => id;
    expect(trainingMatches([group], name, 'a', 'c')).toEqual([]);
    const [row] = trainingMatches([group], name, 'b', 'a');
    expect(row.runId).toBe('second');
    expect(row.title).toBe('Дуэль');
    expect(row.teams[0].score).toBeUndefined();
    expect(row.outcome).toBeUndefined();
    const won = { ...group, status: 'finished', winner_team_ids: ['b'] };
    expect(trainingMatches([won], name, 'b')[0].outcome).toBe('Победа');
    expect(trainingMatches([won], name, 'a')[0].outcome).toBe('Поражение');
    expect(trainingMatches([won], name, undefined, 'a')[0].outcome).toBeUndefined();
    expect(trainingMatches([{ ...won, winner_team_ids: [], scores_by_team: { a: 3, b: 3 } }], name, 'b')[0].outcome).toBe('Ничья');
    expect(trainingMatches([{ ...won, winner_team_ids: [], scores_by_team: {} }], name, 'b')[0].outcome).toBeUndefined();
    group.status = 'finished';
    group.finished_at = '2026-12-27T10:10:01Z';
    expect(trainingMatches([group], name)[0].playedAt).toBe(group.finished_at);
    expect(trainingMatches([group], name, undefined, 'b')[0].teams[1].score).toBe(84);
    const duel = { ...group, participant_names: { b: 'Средние боты' } };
    expect(trainingMatches([duel], name)[0].teams[1].name).toBe('Средние боты');
  });
  it('не раскрывает будущие матчи и очки при показе серии по очереди', () => {
    const match: CompetitionMatchDto = {
      match_id: 'm',
      played_at: '2026-12-27T10:14:32Z',
      round_index: 1,
      team_ids: ['a', 'b'],
      status: 'running',
      run_ids_by_team: { a: 'ra', b: 'rb' },
      scores_by_team: { a: 3, b: 5 },
      placements_by_team: {},
      advanced_team_ids: [],
      tie_break_reason: null,
    };
    const series = {
      rounds: [{ round_index: 1, matches: [match] }],
      title: 'Финал',
      presentation_mode: 'sequential',
    } as CompetitionDto;
    expect(teamTournaments([series], 'c')).toEqual([]);
    expect(teamTournaments([series], 'a')[0].matches[0].runId).toBeUndefined();
    expect(teamTournaments([series], 'a')[0].matches[0].playedAt).toBeNull();
    series.broadcast = {
      run_id: 'ra',
      match_id: 'm',
      round_index: 1,
      match_number: 1,
      match_count: 1,
      phase: 'playing',
    };
    expect(teamTournaments([series], 'a', 'b')[0].matches[0].runId).toBe('rb');
    expect(teamTournaments([series], 'a')[0].matches[0].teams[0].score).toBeUndefined();
    match.status = 'finished';
    expect(teamTournaments([series], 'a')[0].matches[0].playedAt).toBe(match.played_at);
    expect(teamTournaments([series], 'a')[0].matches[0].teams[0].score).toBe(3);
  });
});

it('names the publishing target and distinguishes draft, reserve and playing versions', () => {
  expect(publishLabel({ title_accusative: 'Оленя' }, 1)).toBe('Опубликовать Оленя · место 1');
  expect(publishLabel({})).toBe('Опубликовать код');
  expect(programVersion({ revision: 34, published: 1 }, false)).toEqual({ label: 'Сохранено', detail: 'играет v1' });
  expect(programVersion({ revision: 35, published: 1 }, true)).toEqual({ label: 'Сохранено', detail: 'в запасе v1' });
  expect(programVersion({ revision: 34 }, false)).toEqual({ label: 'Сохранено', detail: 'не опубликовано' });
  expect(programVersion({ revision: 0 }, true)).toEqual({ label: 'Стартовый шаблон', detail: 'не опубликовано' });
});

it('only displays publication numbers and uses the publication status for new drafts', () => {
  expect(versionLabel({ revision: 34 })).toBe('Черновик сохранён · не опубликован');
  expect(versionLabel({ revision: 34, published: 1, draft_published: true })).toBe('Играет версия 1');
  expect(versionLabel({ revision: 35, published: 1, draft_published: false })).toBe('Играет версия 1 · есть новый черновик');
  expect(versionLabel({ published: 1 })).toBe('Играет версия 1');
});

describe('roster and presentation for a new game', () => {
  it('does not guess the inflection or reveal hidden roles', () => {
    const port: Roster = {
      ...roster, size: 2, staff: false, me: 'a1',
      types: [{ title: 'Старший штурман', key: 'pilot', description: '' }],
    };
    const pending = { ...team, ready: false };
    const seats = ['bridge', 'watch'];
    const crew = [{ slot: 'bridge', name: 'Ира', character: 'pilot' }];
    expect(readiness(pending, crew, seats, port)).toEqual([
      'Место 1 · Старший штурман · код не опубликован', 'Свободно место 2',
    ]);
    expect(readiness(pending, crew, seats, { ...port, me: 'free' })).toEqual(['Свободно место 2']);
    expect(readiness(pending, crew, seats, { ...port, me: 'free', staff: true })).toHaveLength(2);
    expect(readiness(team, crew, seats, port)).toEqual([]);
    expect(publishLabel(port.types[0])).toBe('Опубликовать код');
    expect(publishLabel({ title_accusative: 'Старшего штурмана' }, 2)).toBe('Опубликовать Старшего штурмана · место 2');
  });
  it('excludes byes, supports variable team counts and shows seconds for short games', () => {
    expect(firstRoundMatches(7, 2, 2)).toBe(3);
    expect(firstRoundMatches(7, 3, 5)).toBe(2);
    expect(firstRoundMatches(5, 3, 4)).toBe(1);
    expect(firstRoundMatches(2, 3, 5)).toBe(0);
    expect(seriesEstimate(1, 'sequential', 1, false, 500, [], 90)?.duration).toBe('47 с');
  });
  it('uses the game tempo and the median of played matches, without speeding up selection', () => {
    const archive = [101, 51, 151].map(replay_frame_count => ({ replay_frame_count, kind: 'duel' } as LobbyMatchGroupDto));
    expect(seriesEstimate(10, 'hosted', 2, false, 457, archive, 900)).toMatchObject({
      duration: '6 мин', turns: 100, observed: 3, clock: 2,
    });
    expect(seriesEstimate(10, 'hosted', 2, true, 457, [], 100)?.duration).toEqual('10 мин');
    expect(seriesEstimate(10, 'instant', 1, false, 457, archive)).toBeUndefined();
    expect(seriesEstimate(10, 'hosted', 2, true, 100, [])).toBeUndefined();
  });
});
