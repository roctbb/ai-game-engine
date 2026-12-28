import { afterEach, describe, expect, it, vi } from 'vitest';
import type { GameDto } from './api';
import { matchSize, teamSize, saveLobbyDraft, takeLobbyDraft } from './lobbySetup';

function tab() {
  const values = new Map<string, string>();
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
  };
}

const draft = { game_id: 'g', title: 'Серия', access: 'code' as const, access_code: 'abc', max_teams: 12 };

describe('lobby creation', () => {
  afterEach(() => { vi.useRealTimers(); });
  it('distinguishes match teams from player and program counts', () => {
    const game = { min_players_per_match: 2, max_players_per_match: 3, active_version_id: '1',
      versions: [{ version_id: '1', team_play: {} }] } as GameDto;
    expect(matchSize(game)).toBe('2–3 команды');
    expect(matchSize({ ...game, versions: [], max_players_per_match: 2 })).toBe('2 игрока');
    expect(teamSize(3, true)).toContain('От 1 до 3 участников, 3 программы');
    expect(teamSize(2, false)).toBe('2 участника, 2 программы.');
  });
  it('restores a new form once in its own tab and excludes unrelated fields', () => {
    const storage = tab();
    const form = { ...draft, guard_room_id: 'private', fair_mode: true };
    saveLobbyDraft(storage, form);
    expect(takeLobbyDraft(tab())).toBeNull();
    expect(takeLobbyDraft(storage)).toEqual(draft);
    expect(takeLobbyDraft(storage)).toBeNull();
  });
  it('discards disabled codes, expired drafts and invalid data', () => {
    vi.useFakeTimers();
    const storage = tab();
    saveLobbyDraft(storage, { ...draft, access: 'public' });
    expect(takeLobbyDraft(storage)?.access_code).toBe('');
    saveLobbyDraft(storage, draft);
    vi.advanceTimersByTime(15 * 60_000);
    expect(takeLobbyDraft(storage)).toBeNull();
    saveLobbyDraft(storage, { ...draft, max_teams: NaN });
    expect(takeLobbyDraft(storage)).toBeNull();
  });
});
