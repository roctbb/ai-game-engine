import { describe, expect, it } from 'vitest';
import { crests, crestById, crestOwners, shieldNumber, suggestedCrest } from './teamCrests';

describe('team crest selection', () => {
  const teams = [
    { id: 'a', name: 'Звёзды', crest: 'star' },
    { id: 'b', name: 'Крепость', crest: 'tower' },
  ];

  it('reserves the other team’s symbol, and offers only free symbols on creation', () => {
    expect(crestOwners(teams, 'a')).toEqual(new Map([['tower', 'Крепость']]));
    expect(crestOwners(teams).get('star')).toBe('Звёзды');
    expect(suggestedCrest(teams)).toBe('stag');
    expect(suggestedCrest(teams.slice(1))).toBe('star');
    expect(crestOwners([{ ...teams[0], crest: 'stag' }, teams[1]]).has('star')).toBe(false);
  });

  it('handles a full catalog without blocking creation or losing newly released symbols', () => {
    const full = crests.map(({ id }) => ({ id, name: id, crest: id }));
    expect(new Set(full.map((t) => t.id)).size).toBe(crests.length);
    expect(suggestedCrest(full)).toBeUndefined();
    const next = [...full.slice(1), { id: 'extra', name: 'Пилоты', crest: 'shield-1' }];
    expect(suggestedCrest(next)).toBe('star');
    expect(crestOwners(next).size).toBe(crests.length - 1);
    expect(shieldNumber('shield-12')).toBe('12');
    expect(shieldNumber('shield-0')).toBeUndefined();
    expect(crestById('unknown')).toBeUndefined();
  });
});
