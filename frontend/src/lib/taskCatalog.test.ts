import { describe, expect, it } from 'vitest';
import { acceptsPlayers, matchesCatalog, parseTopics, taskCount } from './taskCatalog';

describe('material filters', () => {
  it('matches all query words across title, section, description, slug and tags', () => {
    const task = { title: 'Побег', slug: 'exit', description: 'Уйти от охраны', learning_section: 'Матрицы', topics: ['Подсчёт', 'BFS'] };
    expect(matchesCatalog(task, ' матрицы подсчет  EXIT  bfs уйти побег')).toBe(true);
    expect(matchesCatalog(task, 'bfs два')).toBe(false);
    expect(matchesCatalog(task, '  ')).toBe(true);
  });
  it('deduplicates pasted topics and keeps Russian inflection for totals', () => {
    expect(parseTopics('BFS, мир,\nBFS, сумма,,')).toEqual(['BFS', 'мир', 'сумма']);
    expect([1, 2, 5, 11, 21].map(taskCount)).toEqual(['1 задача', '2 задачи', '5 задач', '11 задач', '21 задача']);
  });
  it('includes exact and boundary match sizes and offers a reset', () => {
    const bounds = { min_players_per_match: 2, max_players_per_match: 4 };
    expect([0, 1, 2, 3, 4, 5].map(n => acceptsPlayers(bounds, n))).toEqual([true, false, true, true, true, false]);
    expect(acceptsPlayers({ ...bounds, max_players_per_match: null }, 3)).toBe(false);
  });
});
