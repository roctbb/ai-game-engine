import type { LobbyDto, UserRole } from './api';

export interface NavigationItem { path: string; label: string; shortLabel?: string; icon: string }

export const ROUTE_ROLES: Record<string, UserRole[]> = {
  games: ['admin'],
  tasks: ['teacher', 'admin'],
  'tasks-section': ['teacher', 'admin'],
  'admin-game-sources': ['admin'],
  'admin-catalog': ['teacher', 'admin'],
  replays: ['teacher', 'admin'],
  'lobby-create': ['teacher', 'admin'],
};

export function roleLandingPath(_role: UserRole): string { return '/lobbies'; }

export function canManageLobbies(role: UserRole): boolean {
  return role === 'admin' || role === 'teacher';
}

export function canListLobby(role: UserRole, lobby: Pick<LobbyDto, 'access' | 'status'>): boolean {
  return canManageLobbies(role) || ['open', 'running', 'paused', 'updating'].includes(lobby.status);
}

type LobbyCard = Pick<LobbyDto, 'access' | 'status' | 'my_team_id' | 'my_status' | 'team_play' | 'teams' | 'max_teams'>;

export function needsLobbyCode(lobby: LobbyCard): boolean {
  return lobby.access === 'code' && !lobby.my_team_id && lobby.my_status !== 'joined';
}

export function studentLobbyAction(lobby: LobbyCard) {
  if (!canListLobby('student', lobby) || lobby.status === 'updating') return 'unavailable';
  if (lobby.my_team_id || lobby.my_status === 'joined') return 'return';
  if (lobby.status === 'paused') return lobby.access === 'public' && !lobby.team_play ? 'watch' : 'unavailable';
  // The list omits private teams. The server checks capacity when a code is submitted.
  if (needsLobbyCode(lobby)) return 'code';
  return lobby.team_play || lobby.teams.length < lobby.max_teams ? 'join' : 'full';
}

export function primaryNavigation(role: UserRole): NavigationItem[] {
  const lobbies = { path: '/lobbies', label: 'Лобби', icon: 'trophy' };
  return role === 'student' ? [lobbies] : [lobbies, { path: '/tasks', label: 'Материалы', icon: 'tasks' }];
}

export function managementNavigation(role: UserRole): NavigationItem[] {
  if (role === 'student') return [];
  const teaching = [
    { path: '/admin/catalog', label: 'Управление задачами', icon: 'tasks' },
    { path: '/replays', label: 'Повторы матчей', icon: 'history' },
  ];
  return role === 'admin' ? [
    { path: '/admin/game-sources', label: 'Система', icon: 'settings' },
    { path: '/games', label: 'Каталог игр', icon: 'games' },
    ...teaching,
  ] : teaching;
}

export function internalNextPath(candidate: unknown, fallback: string): string {
  return typeof candidate === 'string' && candidate.startsWith('/') && !candidate.startsWith('//') && candidate.split(/[?#]/)[0] !== '/login'
    ? candidate : fallback;
}
