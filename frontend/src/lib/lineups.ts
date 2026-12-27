import type { CompetitionMatchDto, LineupRules, PersonalLineup } from './api';

export function availablePrograms(rules: LineupRules, mine: PersonalLineup) {
  const others = Object.entries(mine.choices).filter(([slot]) => slot !== mine.slot);
  return Object.entries(rules.titles).map(([key, title]) => {
    const limit = rules.limits[key];
    const full = limit && others.filter(([, role]) => role === key).length >= limit;
    const revision = mine.programs[key];
    return {
      key,
      title,
      revision,
      blocked: !revision ? 'Нет программы' : full ? 'Лимит в команде' : '',
    };
  });
}

// Never use a future fixture or the match currently being selected as evidence.
export function opponentHistory(
  games: CompetitionMatchDto[], matchId: string, rules: LineupRules, own: string, opponent: string,
) {
  const index = games.findIndex((game) => game.match_id === matchId);
  if (index < 1) return [];
  return games.slice(0, index).flatMap((game, i) => {
    const roles = game.selection?.characters[opponent];
    if (!roles || game.status !== 'finished') return [];
    return [{
      number: i + 1,
      roles: rules.slots.map((slot) => rules.titles[roles[slot]]).join(' · '),
      theirScore: game.scores_by_team[opponent],
      ourScore: game.scores_by_team[own] ?? null,
      place: game.placements_by_team[opponent],
    }];
  }).reverse();
}
