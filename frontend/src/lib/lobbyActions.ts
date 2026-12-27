import type { ActionMenuItem } from '../components/ActionMenu.vue';
import type { CompetitionDto, LobbyDto } from './api';
import type { Team } from './teamLobby';

export function locksLobby(competition: Pick<CompetitionDto, 'status'>): boolean {
  return ['running', 'paused', 'completed'].includes(competition.status);
}

function settingsAction(busy: boolean): ActionMenuItem {
  return { id: 'settings', label: 'Настройки лобби', disabled: busy };
}

function deleteAction(busy: boolean): ActionMenuItem {
  return { id: 'delete', label: 'Удалить лобби', danger: true, disabled: busy };
}

export type LobbyDeletionState = 'checking' | 'allowed' | 'locked' | 'error';

export function lobbyCardActions(state: LobbyDeletionState, busy: boolean): ActionMenuItem[] {
  const items = [settingsAction(busy)];
  if (state === 'allowed') items.push(deleteAction(busy));
  if (state === 'checking') items.push({ id: 'checking', label: 'Проверяем статус турнира…', disabled: true });
  if (state === 'error') items.push({ id: 'error', label: 'Не удалось проверить статус турнира', disabled: true });
  return items;
}

export function lobbyManagementActions(
  lobby: Pick<LobbyDto, 'kind' | 'status' | 'team_play'>,
  tournamentActive: boolean,
  busy: boolean,
  playerActions: ActionMenuItem[] = [],
): ActionMenuItem[] {
  const items = [settingsAction(busy), ...playerActions];
  if (lobby.team_play) items.push({ id: 'copy', label: 'Скопировать ссылку' });
  if (tournamentActive) return items;
  if (lobby.kind === 'training') {
    if (['paused', 'stopped'].includes(lobby.status)) {
      items.push({ id: 'resume', label: 'Возобновить тренировку', disabled: busy });
    }
    if (['open', 'running', 'paused'].includes(lobby.status)) {
      items.push({ id: 'stop', label: 'Остановить тренировку', disabled: busy });
    }
  }
  items.push(deleteAction(busy));
  return items;
}

export function teamActions(team: Team, busy: boolean): ActionMenuItem[] {
  const items: ActionMenuItem[] = team.bot
    ? [{ id: 'refresh_demo', label: 'Обновить программы бота', disabled: busy }]
    : [
        { id: 'rename', label: 'Переименовать', disabled: busy },
        { id: 'crest', label: 'Изменить герб', disabled: busy },
      ];
  if (team.queued) items.push({ id: 'stop', label: 'Убрать из очереди', disabled: busy });
  else if (team.ready) items.push({ id: 'queue', label: 'Поставить в очередь', disabled: busy });
  items.push({
    id: 'disband', label: team.bot ? 'Убрать бота' : 'Распустить команду', danger: true, disabled: busy,
  });
  return items;
}
