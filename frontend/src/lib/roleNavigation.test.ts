import { describe, expect, it } from 'vitest';
import { canListLobby, studentLobbyAction, needsLobbyCode, internalNextPath, primaryNavigation, managementNavigation, roleLandingPath, ROUTE_ROLES } from './roleNavigation';

describe('role-based user journeys', () => {
  it('starts each role at its main workflow', () => {
    expect(roleLandingPath('student')).toBe('/lobbies');
    expect(roleLandingPath('teacher')).toBe('/lobbies');
    expect(roleLandingPath('admin')).toBe('/lobbies');
  });

  it('lists every lobby on the staff landing page without a second management link', () => {
    for (const role of ['admin', 'teacher'] as const) {
      expect(managementNavigation(role).some((item) => item.path.startsWith('/lobbies'))).toBe(false);
      for (const status of ['open', 'draft', 'running', 'paused', 'stopped', 'updating', 'closed'] as const) {
        expect(canListLobby(role, { status, access: 'code' })).toBe(true);
        expect(canListLobby(role, { status, access: 'public' })).toBe(true);
      }
    }
  });

  it('lists active public and code-protected lobbies for students', () => {
    for (const status of ['open', 'draft', 'running', 'paused', 'stopped', 'updating', 'closed'] as const) {
      for (const access of ['public', 'code'] as const) {
        expect(canListLobby('student', { status, access })).toBe(
          ['open', 'running', 'paused', 'updating'].includes(status)
        );
      }
    }
  });

  it.each([true, false])('opens the code form before joining (team play: %s)', (team_play) => {
    const card = {
      access: 'code' as const, status: 'open' as const, team_play,
      my_team_id: null, my_status: 'not_in_lobby', teams: [], max_teams: 4,
    };
    expect(needsLobbyCode(card)).toBe(true);
    expect(studentLobbyAction(card)).toBe('code');
    expect(studentLobbyAction({ ...card, status: 'running' })).toBe('code');
    expect(studentLobbyAction({ ...card, access: 'public' })).toBe('join');
    expect(studentLobbyAction({ ...card, status: 'paused' })).toBe('unavailable');
    expect(studentLobbyAction({ ...card, status: 'updating' })).toBe('unavailable');
    const member = { ...card, my_team_id: team_play ? null : 'team-1', my_status: team_play ? 'joined' : 'preparing' };
    expect(needsLobbyCode(member)).toBe(false);
    expect(studentLobbyAction(member)).toBe('return');
    expect(studentLobbyAction({ ...member, status: 'paused' })).toBe('return');
  });

  it('keeps the game catalog in the admin management menu, outside primary navigation', () => {
    for (const role of ['student', 'teacher', 'admin'] as const) {
      expect(primaryNavigation(role).some((item) => item.path === '/games')).toBe(false);
      expect(managementNavigation(role).some((item) => item.path === '/games')).toBe(role === 'admin');
    }
    expect(ROUTE_ROLES.games).toEqual(['admin']);
  });

  it('keeps infrastructure exclusively in the admin management menu', () => {
    for (const role of ['student', 'teacher', 'admin'] as const) {
      expect(primaryNavigation(role).map((item) => item.path)).toEqual(role === 'student' ? ['/lobbies'] : ['/lobbies', '/tasks']);
      expect(managementNavigation(role).some((item) => item.path === '/admin/game-sources')).toBe(role === 'admin');
    }
    expect(managementNavigation('student')).toEqual([]);
    expect(ROUTE_ROLES['admin-game-sources']).toEqual(['admin']);
    expect(ROUTE_ROLES['admin-catalog']).toContain('teacher');
  });

  it('preserves deep links and falls back safely after sign-in', () => {
    expect(internalNextPath('/lobbies/class-1', '/tasks')).toBe('/lobbies/class-1');
    expect(internalNextPath('//example.com', '/tasks')).toBe('/tasks');
    expect(internalNextPath('/login?next=/login', '/lobbies')).toBe('/lobbies');
    expect(internalNextPath(undefined, '/lobbies')).toBe('/lobbies');
  });
});
