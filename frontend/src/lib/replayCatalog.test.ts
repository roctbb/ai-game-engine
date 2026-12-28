import { describe, expect, it } from 'vitest';
import { replayCount, replayLocation, replayParticipants } from './replayCatalog';

describe('replay list', () => {
  it('distinguishes missing counters, zero events and real values', () => {
    expect(replayCount(undefined, 'frames')).toBe('— кадров');
    expect(replayCount(0, 'events')).toBe('0 событий');
    expect(replayCount(232, 'frames')).toBe('232 кадра');
    expect(replayCount(11, 'events')).toBe('11 событий');
    expect(replayCount(21, 'events')).toBe('21 событие');
  });
  it('searches and displays the same context', () => {
    expect(replayParticipants({ participant_names: ['А', 'Б'] })).toBe('А · Б');
    expect(replayLocation({ lobby_title: 'Класс', competition_title: 'Кубок' })).toBe('Класс → Кубок');
    expect(replayLocation({})).toBe('');
  });
});
