import { expect, it } from 'vitest';
import { matchFilters, matchQuery, rememberMatchList, takeMatchPosition } from './competitionFilters';

it('restores both filters and clears them without losing other query parameters', () => {
  const query = matchQuery({ lobby: 'winter' }, 'mine', 'spark');
  expect(matchFilters(query)).toEqual({ scope: 'mine', participant: 'spark' });
  expect(matchQuery(query, 'all', '')).toEqual({ lobby: 'winter' });
  expect(matchFilters({ scope: 'unknown', participant: ['a', 'b'] })).toEqual({ scope: 'all', participant: '' });
});

it('restores scroll once, only for the same filtered competition', () => {
  rememberMatchList('/cup?scope=mine', 734);
  expect(takeMatchPosition('/cup')).toBeUndefined();
  rememberMatchList('/cup?scope=mine', 734);
  expect(takeMatchPosition('/cup?scope=mine')).toBe(734);
  expect(takeMatchPosition('/cup?scope=mine')).toBeUndefined();
});
