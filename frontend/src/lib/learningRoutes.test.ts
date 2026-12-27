import { describe, expect, it } from 'vitest';
import { learningRoutes, routeOrder } from './learningRoutes';

describe('рекомендации к занятию', () => {
  it('показывает основную задачу перед практикой и лабиринт перед двумя вариантами сбора', () => {
    const tasks = ['space_miner_v1', 'river_planks_v1', 'robot_vacuum_v1', 'oxygen_maze_v1', 'gate_keys_v1'];
    expect(tasks.map(slug => ({ slug })).sort(routeOrder).map(t => t.slug)).toEqual([
      'gate_keys_v1', 'river_planks_v1', 'oxygen_maze_v1', 'space_miner_v1', 'robot_vacuum_v1',
    ]);
    expect(learningRoutes.get('river_planks_v1')?.label).toBe('Дополнительная практика');
  });

  it('предлагает равноправные продолжения гонки и сохраняет порядок остальных пакетов', () => {
    const a = { slug: 'energy_race_v1' };
    const b = { slug: 'trap_coin_duel_v1' };
    expect(routeOrder({ slug: 'gem_race_v1' }, a)).toBeLessThan(0);
    expect(routeOrder(a, b)).toBe(0);
    expect(routeOrder({ slug: 'custom_a' }, { slug: 'custom_b' })).toBe(0);
    expect(learningRoutes.has('custom_a')).toBe(false);
  });
});
