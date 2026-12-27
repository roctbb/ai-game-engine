import { describe, expect, it, vi } from 'vitest';
import { proveInClassroom } from './guardProof';

const challenge = { ticket: 'operation-ticket', items: [{ id: 'proof-a', token: 'lan-token', url: 'https://lan.example/v1/browser-proof', challenge: 'signed-challenge' }] };

describe('classroom LAN proof', () => {
  it('sends only one-use proof data to the LAN, without app credentials', async () => {
    const fetchLocal = vi.fn().mockResolvedValue({ ok: true });
    const result = await proveInClassroom(challenge, fetchLocal);
    expect(result).toEqual({ 'X-Guard-Ticket': 'operation-ticket', 'X-Guard-Proofs': 'proof-a' });
    const [url, options] = fetchLocal.mock.calls[0];
    expect(url).toBe(challenge.items[0].url);
    expect(options).toMatchObject({ credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer', cache: 'no-store' });
    expect(JSON.parse(options.body)).toEqual({ token: 'lan-token', challenge: 'signed-challenge' });
  });

  it.each(['http://lan.example/v1/browser-proof', 'https://user:pass@lan.example/v1/browser-proof',
    'https://lan.example/wrong', 'https://lan.example/v1/browser-proof?token=leak'])('rejects invalid proof endpoints: %s', async url => {
    const fetchLocal = vi.fn();
    await expect(proveInClassroom({ ...challenge, items: [{ ...challenge.items[0], url }] }, fetchLocal)).rejects.toThrow();
    expect(fetchLocal).not.toHaveBeenCalled();
  });

  it('retains the handle when a LAN response is lost, for authoritative consumption by Guard', async () => {
    const fetchLocal = vi.fn().mockRejectedValue(new Error('response lost'));
    expect(await proveInClassroom(challenge, fetchLocal)).toEqual({ 'X-Guard-Ticket': 'operation-ticket', 'X-Guard-Proofs': 'proof-a' });
  });
});
