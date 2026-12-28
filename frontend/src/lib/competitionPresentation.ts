import type { AntiplagiarismWarningDto, CompetitionMatchDto, CompetitionRunItemDto } from './api';

/** Older manually resolved ties may only have scores in their frozen run payload. */
export function competitionMatchScores(match: CompetitionMatchDto, runs: CompetitionRunItemDto[]): Record<string, number> {
  const result: Record<string, number> = {};
  const runIds = new Set(Object.values(match.run_ids_by_team));
  for (const run of runs) {
    if (!runIds.has(run.run_id)) continue;
    const scores = run.result_payload?.scores;
    if (!scores || typeof scores !== 'object' || Array.isArray(scores)) continue;
    for (const [teamId, score] of Object.entries(scores)) {
      if (match.team_ids.includes(teamId) && typeof score === 'number' && Number.isFinite(score)) result[teamId] = score;
    }
  }
  return { ...result, ...match.scores_by_team };
}

export function requiresTieDecision(match: CompetitionMatchDto): boolean {
  return match.status === 'awaiting_tiebreak' && !match.tie_break_reason?.startsWith('Сбой');
}

export function tieHint(count: number, seats: number, staff: boolean): string {
  const title = count === 1 ? 'Одна ничья' : count === 2 ? 'Две ничьи' : 'Ничьих в раунде — ' + count;
  if (!staff) return title + '. Ждём решения организатора.';
  if (seats === 1) return title + '. Выберите ' + (count > 1 ? 'по одному участнику' : 'одного участника') + ' для следующего раунда.';
  return title + '. Выберите участников для следующего раунда. Мест в каждом матче — ' + seats + '.';
}

/** Keep players above the disputed cutoff selected initially. Staff can review every place. */
export function leadingTeams(match: CompetitionMatchDto, seats: number): string[] {
  if (seats < 2) return [];
  const places = match.team_ids.map(id => match.placements_by_team[id]);
  if (places.some(placement => !Number.isFinite(placement))) return [];
  const cutoff = places.sort((a, b) => a - b)[seats - 1];
  return match.team_ids.filter(id => match.placements_by_team[id] < cutoff);
}

export function splitComparisons(warnings: AntiplagiarismWarningDto[], botIds: Set<string>) {
  const students: AntiplagiarismWarningDto[] = [];
  const bots: AntiplagiarismWarningDto[] = [];
  for (const pair of warnings) {
    (botIds.has(pair.team_a_id) || botIds.has(pair.team_b_id) ? bots : students).push(pair);
  }
  return { students, bots };
}
