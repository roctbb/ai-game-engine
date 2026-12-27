export interface GuardChallenge {
  ticket: string;
  items: Array<{ id: string; token: string; url: string; challenge?: string }>;
}

export async function proveInClassroom(challenge: GuardChallenge, fetchLocal = fetch): Promise<HeadersInit> {
  if (!Array.isArray(challenge.items) || challenge.items.length < 1 || challenge.items.length > 4) {
    throw new Error('Guard вернул некорректное подтверждение сети');
  }
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10000);
  try {
    const pending = challenge.items.map(async item => {
      const url = new URL(item.url);
      if (url.protocol !== 'https:' || url.username || url.password || url.pathname !== '/v1/browser-proof' || url.search || url.hash) {
        throw new Error('Guard вернул некорректный адрес учебной сети');
      }
      try {
        const response = await fetchLocal(url.href, {
          method: 'POST', mode: 'cors', credentials: 'omit', cache: 'no-store', redirect: 'error',
          referrerPolicy: 'no-referrer', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token: item.token, ...(item.challenge ? { challenge: item.challenge } : {}) }),
          signal: controller.signal,
        });
        return { id: item.id, confirmed: response.ok };
      } catch { return { id: item.id, confirmed: false }; }
    });
    const results = await Promise.race([
      Promise.any(pending.map(value => value.then(result => result.confirmed ? result : Promise.reject(Error('unconfirmed')))))
        .then(result => [result]).catch(() => Promise.all(pending)),
      Promise.all(pending),
    ]);
    results.sort((a, b) => Number(b.confirmed) - Number(a.confirmed));
    return { 'X-Guard-Ticket': challenge.ticket, 'X-Guard-Proofs': results.map(item => item.id).join(',') };
  } finally {
    controller.abort();
    clearTimeout(timeout);
  }
}
