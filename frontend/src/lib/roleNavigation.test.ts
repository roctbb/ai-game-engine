import { describe, expect, it } from 'vitest';
import { canListLobby, internalNextPath, primaryNavigation, profileNavigation, roleLandingPath, ROUTE_ROLES } from './roleNavigation';

describe('role-based user journeys', () => {
  it('starts each role at its main workflow', () => {
    expect(roleLandingPath('student')).toBe('/lobbies');
    expect(roleLandingPath('teacher')).toBe('/lobbies');
    expect(roleLandingPath('admin')).toBe('/lobbies');
  });

  it('lists every lobby on the staff landing page without a second profile link', () => {
    for (const role of ['admin', 'teacher'] as const) {
      expect(profileNavigation(role).some((item) => item.path.startsWith('/lobbies'))).toBe(false);
      for (const status of ['open', 'draft', 'running', 'paused', 'stopped', 'updating', 'closed'] as const) {
        expect(canListLobby(role, { status, access: 'code' })).toBe(true);
        expect(canListLobby(role, { status, access: 'public' })).toBe(true);
      }
    }
  });

  it('keeps code-only and inactive lobbies out of the student list', () => {
    for (const status of ['open', 'draft', 'running', 'paused', 'stopped', 'updating', 'closed'] as const) {
      expect(canListLobby('student', { status, access: 'code' })).toBe(false);
      expect(canListLobby('student', { status, access: 'public' })).toBe(
        ['open', 'running', 'paused', 'updating'].includes(status)
      );
    }
  });

  it('keeps the game catalog in the admin profile, outside primary navigation', () => {
    for (const role of ['student', 'teacher', 'admin'] as const) {
      expect(primaryNavigation(role).some((item) => item.path === '/games')).toBe(false);
      expect(profileNavigation(role).some((item) => item.path === '/games')).toBe(role === 'admin');
    }
    expect(ROUTE_ROLES.games).toEqual(['admin']);
  });

  it('keeps infrastructure exclusively in the admin profile', () => {
    for (const role of ['student', 'teacher', 'admin'] as const) {
      expect(primaryNavigation(role).map((item) => item.path)).toEqual(role === 'student' ? ['/lobbies'] : ['/lobbies', '/tasks']);
      expect(profileNavigation(role).some((item) => item.path === '/admin/game-sources')).toBe(role === 'admin');
    }
    expect(profileNavigation('student')).toEqual([]);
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
