import type { RunWatchContextDto } from './api';

type Participant = RunWatchContextDto['participants'][number];

export function matchMembers(
  players: unknown,
  team: Participant,
  roles: Record<string, string>,
) {
  const members: { slot: string; author: string; hero: string }[] = [];
  if (Array.isArray(players)) {
    for (const player of players) {
      if (!player || player.team_id !== team.team_id || typeof player.slot !== 'string') continue;
      const slot = player.slot;
      const role = typeof player.role === 'string' ? player.role : slot;
      members.push({
        slot,
        author: team.names_by_slot?.[slot] || player.name || '',
        hero: roles[role] || role,
      });
    }
  }
  for (const [slot, author] of Object.entries(team.names_by_slot ?? {})) {
    if (!members.some(member => member.slot === slot)) members.push({ slot, author, hero: slot });
  }
  return members;
}
