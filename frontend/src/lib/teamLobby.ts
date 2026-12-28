import type { CompetitionDto, LobbyDto, LobbyMatchGroupDto } from './api';

import { showStatus } from './competitionShow';

export interface Position {
  slot?: string;
  character?: string;
  published?: number;
  revision?: number;
  code?: string;
  reserves?: Record<string, Position>;
}

export function publishLabel(hero: string, seat?: number): string {
  const name = new Map([
    ['Олень', 'Оленя'], ['Эльф', 'Эльфа'], ['Гринч', 'Гринча'], ['Снеговик', 'Снеговика'],
  ]).get(hero);
  const title = name ? 'Опубликовать ' + name : 'Опубликовать код';
  return seat ? title + ' · место ' + seat : title;
}

export function programVersion(position: Position, reserve: boolean) {
  const { revision, published } = position;
  const live = published ? (reserve ? 'В запасе v' : 'Играет v') + published : 'Не опубликовано';
  if (revision && published === revision) return { label: live, detail: 'изменений нет' };
  return {
    label: revision ? 'Черновик v' + revision : 'Стартовый шаблон',
    detail: live.toLocaleLowerCase('ru'),
  };
}

export interface Member extends Position {
  name: string;
  team_id?: string;
  positions?: Record<string, Position>;
  covers?: Record<string, Position>;
}

export interface Team {
  id: string;
  name: string;
  bot: boolean;
  training_only: boolean;
  captain: string;
  crest?: string | null;
  queued: boolean;
  ready: boolean;
}

export interface Roster {
  captain_fills_vacancies?: boolean;
  closed_lineups?: { initiative: string } | null;
  me: string;
  staff: boolean;
  size: number;
  bounds: number[];
  locked: boolean;
  teams: Team[];
  members: Record<string, Member>;
  invites: Record<string, { team_id: string; to: string }>;
  types: { key: string; title: string; description: string; maximum?: number | null }[];
}

export interface Player extends Position {
  covered?: boolean;
  seatNumber?: number;
  name: string;
  uid?: string;
  slot: string;
}

// Limits apply to the starting lineup, never to a private reserve program.
export function fullRoles(types: Roster['types'], players: Player[], ownSlot?: string) {
  const full = new Map<string, Player[]>();
  for (const { key, maximum } of types) {
    if (!maximum) continue;
    const holders = players.filter(p => p.slot !== ownSlot && p.character === key);
    if (holders.length >= maximum) full.set(key, holders);
  }
  return full;
}

export function rosterPlayers(team: Team, data: Roster, slots: string[], lineup: string[]): Player[] {
  if (team.bot) return slots.map((slot, i) => ({ slot, name: 'Бот ' + (i + 1), character: lineup[i] }));
  const result: Player[] = [];
  for (const [uid, member] of Object.entries(data.members)) {
    if (member.team_id !== team.id) continue;
    if (member.positions) {
      for (const slot of slots) {
        const pos = member.positions[slot];
        if (pos) result.push({ ...pos, slot, uid, name: member.name });
      }
    } else if (member.slot) {
      result.push({ ...member, slot: member.slot, uid });
      for (const [slot, pos] of Object.entries(member.covers ?? {})) {
        result.push({ ...pos, slot, uid, name: member.name, covered: true, seatNumber: slots.indexOf(slot) + 1 });
      }
    }
  }
  return result.sort((a, b) => slots.indexOf(a.slot) - slots.indexOf(b.slot));
}

export function reserveProgram(member: Position | undefined, role: string): Position | undefined {
  const options = member?.reserves;
  return options && Object.hasOwn(options, role) ? options[role] : undefined;
}

export function activePosition(data: Roster | undefined, slot: string, reserve = ''): Position | undefined {
  const author = data?.members[data.me];
  const position = author?.positions
    ? (author.positions[slot] ?? Object.values(author.positions)[0])
    : author?.covers && Object.hasOwn(author.covers, slot) ? author.covers[slot] : author;
  return reserveProgram(position, reserve) ?? position;
}

// A human may choose any character in any seat. Only remap when the
// demonstration lineup unambiguously pairs a character with one template.
export function templateSlot(p: Position | undefined, slots: string[], lineup: string[]): string {
  const role = p?.character;
  const index = role ? lineup.indexOf(role) : -1;
  if (role && index >= 0 && lineup.lastIndexOf(role) === index && slots[index]) return slots[index];
  return p?.slot ?? '';
}

export function draftKey(lobby: string, roster: Roster, p: Position) {
  const member = roster.members[roster.me];
  const slot = member?.positions ? p.slot + ':' : p.slot && member?.covers?.[p.slot] ? 'cover:' + p.slot + ':' : '';
  return 'arena:draft:' + lobby + ':' + roster.me + ':' + slot + p.character;
}

export function statusText(t: Team, lobby: LobbyDto, count: number, size: number) {
  if (lobby.playing_team_ids.includes(t.id)) return 'В матче';
  if (t.queued) return 'В очереди';
  if (t.ready) return t.bot ? 'Демо' : 'Готовы';
  return count < size ? 'Не готова · ' + count + '/' + size : 'Не готова';
}

export function tournamentTeams(teams: Team[]) {
  return teams.filter((t) => !t.bot && !t.training_only);
}

export interface MatchRow {
  id: string;
  title: string;
  playedAt?: string | null;
  runId?: string;
  showId?: string;
  teams: { id: string; name: string; score?: number }[];
  finished: boolean;
  outcome?: 'Победа' | 'Ничья' | 'Поражение';
  ownTeamId?: string;
  status: string;
}

const trainingStatus: Record<string, string> = {
  queued: 'В очереди',
  pending: 'Подготовка',
  simulation: 'Идёт расчёт',
  replay: 'Идёт показ',
  result: 'Итоги',
  finished: 'Завершён',
};
const competitionStatus: Record<string, string> = {
  pending: 'Ожидает старта',
  running: 'Идёт матч',
  finished: 'Завершён',
  awaiting_tiebreak: 'Ничья',
  auto_advanced: 'Без игры',
};
const localTime = new Intl.DateTimeFormat('ru-RU', {
  day: '2-digit',
  month: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
});

function ownOutcome(group: LobbyMatchGroupDto, own: string | undefined, finished: boolean): MatchRow['outcome'] {
  if (!finished || !own || !group.team_ids.includes(own)) return;
  const winners = group.winner_team_ids;
  if (winners.length) {
    if (!winners.includes(own)) return 'Поражение';
    return winners.length === 1 ? 'Победа' : 'Ничья';
  }
  const scores = group.team_ids.map(id => group.scores_by_team[id]);
  if (scores.length > 1 && scores.every(Number.isFinite) && new Set(scores).size === 1) return 'Ничья';
}

export function trainingMatches(
  groups: LobbyMatchGroupDto[],
  teamName: (id: string) => string,
  own?: string,
  filter?: string,
): MatchRow[] {
  return groups
    .filter((g) => !filter || g.team_ids.includes(filter))
    .map((g) => {
      const finished = g.status === 'finished' || g.status === 'result';
      const index = g.team_ids.indexOf(own || filter || '');
      const kind = { training: 'Тренировка', duel: 'Дуэль', practice: 'Проба с ботами' }[
        g.kind ?? 'training'
      ];
      return {
        id: g.run_ids[0] || g.group_id,
        title: kind,
        playedAt: g.started_at || g.finished_at,
        ownTeamId: own,
        outcome: ownOutcome(g, own, finished),
        runId: g.run_ids[index] || g.run_ids[0],
        teams: g.team_ids.map((id) => ({
          id,
          name: g.participant_names?.[id] || teamName(id),
          score: finished ? g.scores_by_team[id] : undefined,
        })),
        finished,
        status: trainingStatus[g.status] || 'Подготовка',
      };
    });
}

export interface TeamTournament {
  id: string;
  title: string;
  date: string;
  result: string;
  matches: MatchRow[];
}

export const tournamentStatus: Record<CompetitionDto['status'], string> = {
  draft: 'Подготовка',
  running: 'Идёт турнир',
  paused: 'Пауза',
  completed: 'Подведение итогов',
  finished: 'Завершён',
};

export function tournamentDate(cup: CompetitionDto) {
  return cup.created_at ? localTime.format(new Date(cup.created_at)) : '';
}

export function teamTournaments(series: CompetitionDto[], teamId: string, own?: string): TeamTournament[] {
  return series.flatMap((s) => {
    const matches = tournamentMatches(s, teamId, own);
    if (!matches.length) return [];
    const rank = s.status === 'finished' && s.standings?.find((row) => row.team_id === teamId)?.rank;
    return [{
      id: s.competition_id,
      title: s.title,
      date: tournamentDate(s),
      result: rank ? rank + '-е место' : tournamentStatus[s.status],
      matches,
    }];
  });
}

function tournamentMatches(s: CompetitionDto, teamId: string, own?: string): MatchRow[] {
  return s.rounds.flatMap((round) =>
    round.matches.flatMap((m, i) => {
      if (!m.team_ids.includes(teamId) || m.status === 'auto_advanced') return [];
      const currentShow = s.hosted_show?.match_id === m.match_id ? s.hosted_show : null;
      const showing = s.broadcast?.match_id === m.match_id;
      const finished = m.status === 'finished' || m.status === 'awaiting_tiebreak';
      const canWatch = finished || showing || !s.presentation_mode || s.presentation_mode === 'instant';
      const runId =
        m.run_ids_by_team[own || ''] || m.run_ids_by_team[teamId] || Object.values(m.run_ids_by_team)[0];
      const label = s.rounds.length > 1 ? 'Раунд ' + round.round_index + ' · матч ' : 'Матч ';
      return [
        {
          id: m.match_id,
          ownTeamId: own,
          title: label + (i + 1),
          playedAt: canWatch ? m.played_at : null,
          showId: currentShow && !finished ? s.competition_id : undefined,
          status:
            currentShow && !finished
              ? showStatus(currentShow)
              : showing && !finished
                ? 'Идёт показ'
                : !canWatch
                  ? 'Ожидает показа'
                  : competitionStatus[m.status],
          runId: canWatch ? runId : undefined,
          finished,
          teams: m.team_ids.map((id) => ({
            id,
            name: s.participant_names?.[id] || 'Команда',
            score: finished ? m.scores_by_team[id] : undefined,
          })),
        },
      ];
    }),
  );
}
