import type { LocationQuery } from 'vue-router';

export function matchFilters(query: LocationQuery) {
  return {
    scope: query.scope === 'mine' ? 'mine' : 'all',
    participant: typeof query.participant === 'string' ? query.participant : '',
  };
}

export function matchQuery(query: LocationQuery, scope: string, participant: string) {
  const result = { ...query };
  if (scope === 'mine') result.scope = 'mine';
  else delete result.scope;
  if (participant) result.participant = participant;
  else delete result.participant;
  return result;
}

// Both browser Back and the replay's return link remount the list before its data arrives.
let returnPosition: { path: string; top: number } | undefined;

export function rememberMatchList(path: string, top: number) {
  returnPosition = { path, top };
}

export function takeMatchPosition(path: string) {
  const previous = returnPosition;
  returnPosition = undefined;
  return previous?.path === path ? previous.top : undefined;
}
