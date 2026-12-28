import type { GameDto, LobbyAccess } from './api';
import { countWord } from './countWord';

export function matchSize(game: GameDto) {
  const min = game.min_players_per_match ?? 2;
  const max = game.max_players_per_match ?? min;
  const play = game.versions.find(version => version.version_id === game.active_version_id)?.team_play;
  const unit = play ? countWord(max, 'команда', 'команды', 'команд') : countWord(max, 'игрок', 'игрока', 'игроков');
  return (min === max ? max : min + '–' + max) + ' ' + unit;
}

export function programCount(count: number) {
  return count + ' ' + countWord(count, 'программа', 'программы', 'программ');
}

export function teamSize(slots: number, canFill: boolean) {
  const count = canFill && slots > 1 ? 'От 1 до ' + slots + ' участников' :
    slots + ' ' + countWord(slots, 'участник', 'участника', 'участников');
  return count + ', ' + programCount(slots) + '.' +
    (canFill && slots > 1 ? ' Капитан может занять свободные места.' : '');
}

interface LobbyDraft {
  title: string;
  game_id: string;
  access: LobbyAccess;
  max_teams: number;
  access_code: string;
}
const draftKey = 'arena.new-lobby.guard';

// Only the unfinished creation form, in the same tab, for one explicit login round trip.
export function saveLobbyDraft(storage: Pick<Storage, 'setItem'>, draft: LobbyDraft) {
  const { title, game_id, access, max_teams, access_code } = draft;
  storage.setItem(draftKey, JSON.stringify({
    expires: Date.now() + 15 * 60_000, title, game_id, access, max_teams,
    access_code: access === 'code' ? access_code : '',
  }));
}

export function takeLobbyDraft(storage: Pick<Storage, 'getItem' | 'removeItem'>): LobbyDraft | null {
  const text = storage.getItem(draftKey);
  storage.removeItem(draftKey);
  if (!text) return null;
  try {
    const { expires, title, game_id, access, max_teams, access_code } = JSON.parse(text);
    if (expires > Date.now() && typeof title === 'string' && typeof game_id === 'string' &&
        ['code', 'public'].includes(access) && typeof access_code === 'string' && Number.isInteger(max_teams)) {
      return { title, game_id, access, max_teams, access_code };
    }
  } catch { /* Corrupted or obsolete draft. */ }
  return null;
}
