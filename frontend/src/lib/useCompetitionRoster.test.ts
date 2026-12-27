import { effectScope, nextTick, reactive, ref } from 'vue';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { listEligibleCompetitionTeams } from './api';
import { useCompetitionRoster } from './useCompetitionRoster';

vi.mock('./api', () => ({ listEligibleCompetitionTeams: vi.fn() }));

function setup() {
  const defaults = { online: false, is_bot: false, last_seen_at: null, blocker_reason: null };
  const lobby = ref({
    lobby_id: 'lobby',
    teams: [
      { ...defaults, team_id: 'empty', ready: true },
      { ...defaults, team_id: 'offline', ready: false },
      { ...defaults, team_id: 'bot', ready: true, is_bot: true },
    ],
  });
  const open = ref(false);
  const scope = effectScope();
  const roster = scope.run(() => reactive(useCompetitionRoster(lobby, open)))!;
  return { open, roster, scope };
}

describe('competition roster', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.resetAllMocks();
  });

  it('filters both roster modes and removes a selection when the code is cleared', async () => {
    vi.useFakeTimers();
    vi.mocked(listEligibleCompetitionTeams)
      .mockResolvedValueOnce(['bot', 'offline'])
      .mockResolvedValueOnce(['bot']);
    const { open, roster, scope } = setup();
    expect(listEligibleCompetitionTeams).not.toHaveBeenCalled();
    open.value = true;
    await vi.advanceTimersByTimeAsync(0);
    expect(roster.players.map(team => team.team_id)).toEqual(['offline', 'bot']);
    expect(roster.count).toBe(1);
    roster.mode = 'selected';
    roster.selectedIds = roster.players.map(team => team.team_id);
    expect(roster.count).toBe(2);

    await vi.advanceTimersByTimeAsync(5000);
    expect(roster.selectedIds).toEqual(['bot']);
    expect(roster.count).toBe(1);
    open.value = false;
    await nextTick();
    expect(vi.getTimerCount()).toBe(0);
    scope.stop();
  });

  it('keeps start disabled when the roster cannot be checked', async () => {
    vi.useFakeTimers();
    vi.mocked(listEligibleCompetitionTeams).mockRejectedValueOnce(new Error('offline'));
    const { open, roster, scope } = setup();
    open.value = true;
    await vi.advanceTimersByTimeAsync(0);
    expect(roster.loadFailed).toBe(true);
    expect(roster.players).toEqual([]);
    expect(roster.count).toBe(0);
    scope.stop();
  });
});
