import { afterEach, expect, it, vi } from 'vitest';
import { getLobby } from './api';

afterEach(() => vi.unstubAllGlobals());

it('completes proofs for every affected lobby before retrying the original request', async () => {
  let attempts = 0;
  const challenges = ['one', 'two'].map(id => ({
    lobby_id: id, ticket: `ticket-${id}`,
    items: [{ id: `proof-${id}`, token: `token-${id}`, url: 'https://lan.example/v1/browser-proof' }],
  }));
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (url.startsWith('https://lan.example')) {
      expect(init?.credentials).toBe('omit');
      expect(new Headers(init?.headers).get('X-Session-Id')).toBeNull();
      return new Response('{}', { status: 200 });
    }
    expect(url).toBe('/api/v1/lobbies/one');
    attempts++;
    if (attempts === 1) return new Response(JSON.stringify({ detail: { code: 'guard_proof_required', challenges } }), { status: 428 });
    const admissions = JSON.parse(new Headers(init?.headers).get('X-Guard-Admissions') || '{}');
    expect(admissions).toEqual({ one: { ticket: 'ticket-one', proof_ids: ['proof-one'] }, two: { ticket: 'ticket-two', proof_ids: ['proof-two'] } });
    return new Response(JSON.stringify({ lobby_id: 'one' }), { headers: { 'Content-Type': 'application/json' } });
  });
  vi.stubGlobal('fetch', fetchMock);
  expect((await getLobby('one')).lobby_id).toBe('one');
  expect(attempts).toBe(2);
  expect(fetchMock).toHaveBeenCalledTimes(4);
});

it('preserves the Guard error code for the classroom connection screen', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: {
    code: 'guard_authorization_required', message: 'Подключитесь к учебной сети',
  } }), { status: 403 })));
  await expect(getLobby('one')).rejects.toMatchObject({
    name: 'ApiError', status: 403, details: 'Подключитесь к учебной сети', code: 'guard_authorization_required',
  });
});
