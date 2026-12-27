import { describe, expect, it } from 'vitest';
import { lobbyCardActions, lobbyManagementActions, locksLobby, teamActions } from './lobbyActions';
import type { Team } from './teamLobby';

const room = { kind: 'training', status: 'open', team_play: true } as const;
const team: Team = {
  id: 'a', name: 'Метелица', captain: 'ada', training_only: false, bot: false, ready: true, queued: false,
};
const ids = (items: { id: string }[]) => items.map((item) => item.id);

describe('lobby controls', () => {
  it('limits the card menu to settings and confirmed deletion', () => {
    expect(ids(lobbyCardActions('allowed', false))).toEqual(['settings', 'delete']);
    expect(lobbyCardActions('allowed', false).at(-1)).toMatchObject({ label: 'Удалить лобби', danger: true });
    expect(lobbyCardActions('allowed', true).every((item) => item.disabled)).toBe(true);
    for (const state of ['locked', 'checking', 'error'] as const) {
      expect(ids(lobbyCardActions(state, false).filter((item) => !item.disabled))).toEqual(['settings']);
    }
  });

  it('protects the tournament until the results have been published', () => {
    for (const status of ['running', 'paused', 'completed'] as const) {
      expect(locksLobby({ status })).toBe(true);
    }
    for (const status of ['draft', 'finished'] as const) {
      expect(locksLobby({ status })).toBe(false);
    }
  });

  it('only offers transitions supported by the current lobby status', () => {
    expect(ids(lobbyManagementActions(room, false, false))).toEqual(['settings', 'copy', 'stop', 'delete']);
    expect(ids(lobbyManagementActions({ ...room, status: 'stopped' }, false, false)))
      .toEqual(['settings', 'copy', 'resume', 'delete']);
    expect(ids(lobbyManagementActions({ ...room, status: 'closed' }, false, false)))
      .toEqual(['settings', 'copy', 'delete']);
  });

  it('hides stop, resume and delete during tournaments, including the results phase', () => {
    for (const status of ['open', 'running', 'paused', 'stopped'] as const) {
      expect(ids(lobbyManagementActions({ ...room, status }, true, false))).toEqual(['settings', 'copy']);
    }
  });

  it('includes existing player controls in ordinary lobbies and allows deleting a closed lobby', () => {
    const ordinary = { ...room, team_play: false, status: 'closed' } as const;
    expect(ids(lobbyManagementActions(ordinary, false, false, [{ id: 'code', label: 'Мой код' }])))
      .toEqual(['settings', 'code', 'delete']);
    expect(ids(lobbyManagementActions({ ...ordinary, status: 'paused' }, true, false)))
      .toEqual(['settings']);
  });

  it('only queues a complete team and can undo the selection', () => {
    expect(ids(teamActions(team, false))).toEqual(['rename', 'crest', 'queue', 'disband']);
    expect(ids(teamActions({ ...team, ready: false }, false))).toEqual(['rename', 'crest', 'disband']);
    expect(ids(teamActions({ ...team, queued: true }, false))).toEqual(['rename', 'crest', 'stop', 'disband']);
  });

  it('offers program refresh only for demo teams and marks removal as destructive', () => {
    const demo = teamActions({ ...team, bot: true, queued: true }, false);
    expect(ids(demo)).toEqual(['refresh_demo', 'stop', 'disband']);
    expect(demo.at(-1)).toMatchObject({ label: 'Убрать бота', danger: true });
    expect(teamActions(team, false).at(-1)).toMatchObject({ label: 'Распустить команду', danger: true });
    expect(lobbyManagementActions(room, false, false).at(-1)).toMatchObject({ id: 'delete', danger: true });
  });

  it('blocks overlapping edits while the previous action is pending', () => {
    expect(teamActions(team, true).every((item) => item.disabled)).toBe(true);
    expect(ids(lobbyManagementActions(room, false, true).filter((item) => !item.disabled))).toEqual(['copy']);
  });
});
