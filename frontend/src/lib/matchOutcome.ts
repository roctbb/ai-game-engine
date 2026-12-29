import { gameProfile } from './gameProfile';

/** A match draw is separate from a tournament decision about who advances. */
export function isMatchDraw(
  gameSlug: string | undefined,
  teamIds: readonly string[],
  scores: Readonly<Record<string, number>>,
  metrics?: Readonly<Record<string, unknown>>,
): boolean {
  if (metrics?.draw === true) return true;
  const participants = [...new Set(teamIds.filter(Boolean))];
  const score = gameProfile(gameSlug).drawScore;
  return typeof score === 'number' && participants.length > 1 &&
    participants.every(teamId => scores[teamId] === score);
}

export function matchScoreLabel(score: number | null): string {
  return score === null ? '—' : score.toLocaleString('ru-RU', { maximumFractionDigits: 3 });
}
