import { afterEach, expect, it, vi } from 'vitest';
import { clearStoredSessionId, getGameDocs, getPublicGameDocs, storeSessionId } from './api';

afterEach(() => {
  clearStoredSessionId();
  vi.unstubAllGlobals();
});

it('loads the public guide without sending or clearing the signed-in player session', async () => {
  const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => Response.json({ links: [] }));
  vi.stubGlobal('fetch', fetchMock);
  storeSessionId('player');

  await getPublicGameDocs('sleigh_chase_v1');
  const [url, options] = fetchMock.mock.calls[0];
  expect(url).toBe('/api/v1/public/games/sleigh_chase_v1/docs');
  expect(options?.credentials).toBe('omit');
  expect(new Headers(options?.headers).has('X-Session-Id')).toBe(false);

  await getGameDocs('game_1');
  const [privateUrl, privateOptions] = fetchMock.mock.calls[1];
  expect(privateUrl).toBe('/api/v1/games/game_1/docs');
  expect(new Headers(privateOptions?.headers).get('X-Session-Id')).toBe('player');
});
