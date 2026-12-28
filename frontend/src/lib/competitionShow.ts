import type { CompetitionDto, HostedShow, ShowPhase } from './api';
import { crestById } from './teamCrests';
import { countWord } from './countWord';
import { matchScoreLabel } from './matchOutcome';

export const badgeColors = [
  '#309cec',
  '#935af6',
  '#fe8829',
  '#17ac96',
  '#ff577a',
  '#4572ff',
  '#42b84d',
  '#e87332',
];
export const numberLabel = (n: number) => matchScoreLabel(n);
export const pointsLabel = (n: number) =>
  numberLabel(n) + ' ' + (Number.isInteger(n) ? countWord(n, 'очко', 'очка', 'очков') : 'очка');
export const matchCount = (n: number) => n + ' ' + countWord(n, 'матч', 'матча', 'матчей');

export function sharedVictory(count: number, teams: boolean): string {
  if (teams && count === 3) return 'Три команды разделили первое место';
  if (teams && count === 2) return 'Две команды разделили первое место';
  return 'Первое место разделили ' + count + ' ' + (teams
    ? countWord(count, 'команда', 'команды', 'команд')
    : countWord(count, 'участник', 'участника', 'участников'));
}

// The server already scales duration_ms for the selected playback speed and the final hold.
export function remainingTime(durationMs: number, elapsed: number): string {
  const seconds = Math.max(0, Math.ceil((durationMs - elapsed) / 1000));
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
}

export function scoreGap(value: number): string {
  return numberLabel(value) + ' ' + (Number.isInteger(value) ? countWord(value, 'балл', 'балла', 'баллов') : 'балла');
}

const phaseNames: Record<ShowPhase, string> = {
  intro: 'Ждём начала показа',
  lineup: 'Ведущий представляет участников',
  selection: 'Закрытый выбор героев',
  countdown: 'Обратный отсчёт',
  playing: 'Идёт показ матча',
  result: 'Результат матча',
  standings: 'Промежуточные итоги',
  review: 'Турнирная таблица',
  issue: 'Ждём решения ведущего',
  between_rounds: 'Перерыв между раундами',
  podium: 'Награждение',
  final: 'Итоги турнира',
};

export function showStatus(show: HostedShow) {
  return show.paused_at ? 'Показ на паузе' : phaseNames[show.phase];
}

export function showView(competition: CompetitionDto, show: HostedShow) {
  const round = competition.rounds.find((r) => r.round_index === show.round_index);
  const games = round?.matches.filter((m) => m.status !== 'auto_advanced') ?? [];
  const match = games.find((m) => m.match_id === show.match_id);
  if (!round || !match) return null;
  const series = competition.format === 'balanced_series';
  const ordinal = games.indexOf(match) + 1;
  const roster = new Set(competition.rounds[0].matches.flatMap((m) => m.team_ids));
  const names = competition.participant_names ?? {};
  const name = (id: string) => names[id] || id;
  const members = (id: string) => show.member_names[id] ?? [];
  const entrants = [...roster];
  const badge = (id: string) => entrants.indexOf(id);
  const crest = (id: string) => competition.participant_crests?.[id];
  const color = (id: string) => crestById(crest(id))?.field ?? badgeColors[badge(id) % badgeColors.length];
  const byes = round.matches.filter((m) => m.status === 'auto_advanced').flatMap((m) => m.team_ids);
  const idle = series ? entrants.filter((id) => !match.team_ids.includes(id)) : byes;
  const idleLabel = series
    ? idle.length === 1
      ? 'Пропускает матч'
      : 'Пропускают матч'
    : idle.length === 1
      ? 'Проходит без матча'
      : 'Проходят без матча';
  const title = 'Матч ' + ordinal + ' из ' + games.length;
  const played = games.filter((m) => m.status === 'finished').length;
  const table = competition.standings ?? [];
  const places = new Map(table.map((row) => [row.team_id, row]));
  const scheduled = (id: string) => games.filter((m) => m.team_ids.includes(id)).length;

  function standing(id: string) {
    const row = places.get(id);
    return row?.played ? row.rank + '-е место · ' + pointsLabel(row.points) : 'Первая игра';
  }

  function movement(id: string) {
    const row = places.get(id);
    if (!row?.played || !show.previous_ranks[id] || (row.played === 1 && id in show.points_by_team)) return 0;
    return show.previous_ranks[id] - row.rank;
  }

  const order = [...match.team_ids].sort(
    (a, b) =>
      match.placements_by_team[a] - match.placements_by_team[b] ||
      match.scores_by_team[b] - match.scores_by_team[a],
  );
  const leaders = order.filter((id) => match.placements_by_team[id] === 1);
  const finished = competition.status === 'completed' || competition.status === 'finished';
  const winners = competition.winner_team_ids;
  const tieNote =
    series && table.length > 1 && winners.length === 1 && table[0].points === table[1].points
      ? 'При равенстве очков победу решила сумма игровых счетов — ' +
        numberLabel(table[0].score) +
        ' против ' +
        numberLabel(table[1].score) +
        '.'
      : '';
  const medals = series
    ? table
        .filter((row) => row.rank <= 3)
        .map((row) => ({ id: row.team_id, rank: row.rank, points: row.points as number | null }))
    : winners.map((id) => ({ id, rank: 1, points: null as number | null }));
  // Equal places stay level. Put a sole champion between silver and bronze.
  if (medals.length === 3 && medals[1].rank === 2) [medals[0], medals[1]] = [medals[1], medals[0]];
  const roundRoster = [...new Set(round.matches.flatMap((m) => m.team_ids))];
  const elimination = (show.phase === 'final' ? entrants : roundRoster)
    .map((id) => {
      const rounds = competition.rounds.filter((r) => r.matches.some((m) => m.team_ids.includes(id)));
      const last = rounds[rounds.length - 1];
      const matches = last.matches.filter((m) => m.team_ids.includes(id));
      const game = matches[matches.length - 1];
      const advanced = game.advanced_team_ids.includes(id);
      const winner = winners.includes(id);
      const status = winner
        ? 'Победа'
        : game.status === 'auto_advanced'
          ? 'Без матча'
          : advanced
            ? 'Дальше'
            : game.status === 'awaiting_tiebreak'
              ? 'Ничья'
              : game.status === 'finished'
                ? 'Выбыл'
                : game.replay_of_match_id
                  ? 'Переигровка'
                  : 'Ожидает';
      return { id, round: last.round_index, advanced, winner, status };
    })
    .sort(
      (a, b) =>
        Number(b.winner) - Number(a.winner) || b.round - a.round || Number(b.advanced) - Number(a.advanced),
    );

  const lineupMeta = series
    ? competition.title
    : 'Раунд ' +
      round.round_index +
      (match.attempt_number && match.attempt_number > 1
        ? ' · Переигровка ' + (match.attempt_number - 1)
        : '');
  const entryCount =
    entrants.length +
    ' ' +
    (series
      ? countWord(entrants.length, 'команда', 'команды', 'команд')
      : countWord(entrants.length, 'участник', 'участника', 'участников'));
  const intro = series
    ? entryCount +
      ' · ' +
      matchCount(games.length) +
      ' · по ' +
      match.team_ids.length +
      ' ' +
      countWord(match.team_ids.length, 'команде', 'команды', 'команд') +
      ' в матче'
    : entryCount + ' · На выбывание · ' + matchCount(games.length) + ' в первом раунде';

  return {
    competition,
    show,
    round,
    match,
    games,
    ordinal,
    series,
    name,
    members,
    color,
    badge,
    crest,
    entrants,
    idle,
    idleLabel,
    title,
    played,
    table,
    standing,
    movement,
    scheduled,
    order,
    leaders,
    tieNote,
    winners,
    finished,
    medals,
    elimination,
    lineupMeta,
    intro,
  };
}

export type ShowView = NonNullable<ReturnType<typeof showView>>;

export function elapsedMs(show: HostedShow, serverNow: number) {
  const at = show.paused_at ? Date.parse(show.paused_at) : serverNow;
  return Math.max(0, at - Date.parse(show.started_at));
}

export function acceptsUpdate(
  current: HostedShow | null | undefined,
  update: { round_index: number; revision: number },
) {
  return (
    !current ||
    update.round_index > current.round_index ||
    (update.round_index === current.round_index && update.revision >= current.revision)
  );
}
