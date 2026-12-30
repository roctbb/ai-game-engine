import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { guidePages } from './guidePages';
import { gridChecks, markdownBlocks, splitHeading } from './markdown';

describe('game guide pages', () => {
  it('spaces leading icons separately without breaking compound emoji or plain hint titles', () => {
    expect(splitHeading('🧑‍🎄 Герои')).toEqual({ icon: '🧑‍🎄', title: 'Герои' });
    expect(splitHeading('🎁Поиск подарка')).toEqual({ icon: '🎁', title: 'Поиск подарка' });
    expect(splitHeading('Как найти свою базу?')).toEqual({ title: 'Как найти свою базу?' });
    expect(markdownBlocks('### ❄️ Подарки и погода')[0]).toMatchObject({
      html: '<h3><span class="md-heading-icon" aria-hidden="true">❄️</span> Подарки и погода</h3>',
    });
  });

  it('keeps ordinary guides in the existing heading navigator', () => {
    expect(guidePages('# Игра\n\n## Первый ход\n\n### Пример')).toEqual([]);
    expect(guidePages(readGuide('maze_escape'))).toEqual([]);
  });

  it('keeps fenced markers in the example and separates optional hints from rules', () => {
    const example = '```\n<!-- page ignored -->\n## Example\n<!-- hint -->\n```';
    const source = [
      '# Игра',
      '<!-- page start -->',
      '## Начало',
      'До',
      example,
      '<!-- hint -->',
      '### Как сделать ход?',
      'Ответ',
      '<!-- page field -->',
      '## Поле',
      'После',
    ].join('\r\n');
    expect(guidePages(source)).toEqual([
      {
        id: 'start',
        title: 'Начало',
        body: 'До\n' + example,
        hints: [{ title: 'Как сделать ход?', body: 'Ответ' }],
      },
      { id: 'field', title: 'Поле', body: 'После', hints: [] },
    ]);
  });

  it('does not silently hide content when a heading or unique page ID is missing', () => {
    expect(guidePages('<!-- page start -->\nБез заголовка')).toEqual([]);
    expect(guidePages('<!-- page p -->\n## One\nA\n<!-- page p -->\n## Two\nB')).toEqual([]);
  });

  it('keeps the forest reference, role hints and exact field example available as pages', () => {
    const pages = guidePages(readGuide('enchanted_forest'));
    expect(pages.map((page) => page.id)).toEqual([
      'intro', 'start', 'code', 'field', 'state', 'gifts', 'deer', 'elf', 'grinch', 'turn', 'weather',
      'debug', 'tournament', 'json',
    ]);
    const sections = Object.fromEntries(pages.map((page) => [page.id, page]));
    expect(sections.deer.hints[0]).toMatchObject({ icon: '🎁', title: 'Поиск подарка' });
    for (const page of pages) {
      expect(page.body.trim()).not.toBe('');
      expect(page.body).not.toContain('<!--');
      if (['deer', 'elf', 'grinch'].includes(page.id)) {
        expect(page.hints.length).toBeGreaterThan(0);
        expect(page.body).not.toContain('def make_move');
      }
    }
    const board = markdownBlocks(sections.field.body, 'enchanted_forest_v1').find((block) => 'grid' in block);
    if (!board || !('grid' in board)) throw new Error('Expected the forest board');
    expect(board.grid.image).toBe('/api/v1/renderers/enchanted_forest_v1/renderer/guide/field.webp');
    expect(board.grid.rows).toHaveLength(33);
    expect(gridChecks(board.grid, 3, 2)[1].result).toBe(true);
    expect(gridChecks(board.grid, 8, 5)[3]).toEqual({ expression: 'field[8][5] in "123"', result: false });
    expect(gridChecks(board.grid, 6, 4)[3]).toEqual({ expression: 'field[6][4] in "123"', result: true });
    expect(gridChecks(board.grid, 7, 5).slice(3).map(c => c.result)).toEqual([false, true, true]);
    const example = markdownBlocks(sections.json.body).find((block) => 'json' in block);
    if (!example || !('json' in example)) throw new Error('Expected a downloadable turn');
    const turn = JSON.parse(example.json);
    expect(turn.field[3][2]).toBe('D');
    expect(turn.field[8][5]).toBe('.');
    expect(turn.field[6][4]).toBe('3');
    expect(board.grid.rows).toEqual(turn.field.map((_: string[], y: number) => turn.field.map((col: string[]) => col[y]).join('')));
    expect(turn.state.drift_turns['(8, 5)']).toBe(44);
    expect(turn.state.drift_turns['(6, 4)']).toBe(44);
    expect(turn.state).not.toHaveProperty('drift_owners');
    expect(turn.field[16][1]).toBe('*');
    expect(turn.field[16][3]).toBe('*');
    expect(turn.state.players['(8, 4)'].role).toBe('grinch');
    expect(sections.tournament.body).toContain('20 секунд');
    expect(sections.tournament.body).toContain('Инициатива');
  });

  it('provides direct links for all three roles, without exposing solutions on first read', () => {
    const pages = guidePages(readGuide('sleigh_chase'));
    expect(pages.map((p) => p.id)).toEqual([
      'intro',
      'start',
      'field',
      'elf',
      'gunner',
      'snowman',
      'turn',
      'weather',
      'code',
      'reference',
      'replay',
    ]);
    for (const page of pages) {
      expect(page.body.trim()).not.toBe('');
      expect(page.body).not.toContain('<!--');
      expect(page.body).not.toContain('def make_move');
      for (const hint of page.hints) {
        expect(hint.body.trim()).not.toBe('');
        expect(page.body).not.toContain(hint.title);
      }
      if (['elf', 'gunner', 'snowman'].includes(page.id)) expect(page.hints.length).toBe(3);
    }
    const sections = Object.fromEntries(pages.map((page) => [page.id, page]));
    const field = markdownBlocks(sections.field.body).find((b) => 'grid' in b);
    if (!field || !('grid' in field)) throw new Error('Expected the interactive board');
    expect(field.grid.rows).toHaveLength(17);
    expect(field.grid.rows[0]).toHaveLength(21);
    expect(gridChecks(field.grid, 11, 11)[1]).toEqual({ expression: 'field[11][11] == "T"', result: true });
    expect(gridChecks(field.grid, 2, 9)[2]).toEqual({ expression: 'field[2][9] == "P"', result: true });
    const drill = markdownBlocks(sections.code.hints[0].body).find((b) => 'grid' in b);
    if (!drill || !('grid' in drill)) throw new Error('Expected the delivery exercise');
    expect(gridChecks(drill.grid, 13, 15)[0]).toEqual({ expression: 'field[13][15] == "B"', result: true });
    expect(gridChecks(drill.grid, 12, 15)[1].result).toBe(true);
    for (const [source, filename] of [
      [sections.field.body, 'field.webp'],
      [sections.code.hints[0].body, 'delivery.webp'],
    ]) {
      const illustrated = markdownBlocks(source, 'sleigh_chase_v1').find((b) => 'grid' in b);
      if (!illustrated || !('grid' in illustrated)) throw new Error('Expected an illustrated board');
      expect(illustrated.grid.image).toBe('/api/v1/renderers/sleigh_chase_v1/renderer/guide/' + filename);
    }
    expect(sections.code.body).toContain('make_move(x, y, field, state)');
    expect(sections.elf.body).toContain('state["has_gift"]');
    expect(sections.gunner.body).toContain('"shoot" in state["actions"]');
    expect(sections.gunner.body).toContain('state["ammo"]');
    expect(sections.gunner.body).toContain('renderer/guide/timeline.webp');
    expect(sections.gunner.hints.some((h) => h.body.includes('renderer/guide/double.webp'))).toBe(true);
    expect(sections.intro.body).toContain('300 ходов');
    expect(sections.intro.body).toContain('первым доставит 7 подарков');
    expect(sections.turn.body).toContain('и на 300-м ходу');
    expect(sections.replay.body).toContain('Победа по доставкам');
    expect(sections.snowman.body).toContain('"push" in state["actions"]');
    expect(sections.snowman.body).toContain('зона 3×3');
    expect(sections.snowman.body).toContain('renderer/guide/cover-zone.webp');
    expect(sections.snowman.body).toContain('четырёх соседних клеток');
    expect(sections.snowman.body).toContain('renderer/guide/escort.webp');
    expect(sections.weather.body).toContain('до 300-го хода');
    expect(sections.reference.body).toContain('от 1 до 300');
    expect(sections.replay.body).toContain('↺ Защита');
    expect(readGuide('sleigh_chase')).not.toMatch(
      /\barena\.|import arena|\bwall_up\b|\bfree_base\b|\bdrop\b|\breload\b|\bloaded\b|перезаряд/i,
    );
  });

  it.each([
    ['enchanted_forest', 'renderer/guide/match.webp'],
    ['sleigh_chase', 'renderer/guide/start.webp'],
  ])('shows the map in the introduction and setup in the first match in %s', (slug, map) => {
    const [intro, start] = guidePages(readGuide(slug));
    expect(intro).toMatchObject({ id: 'intro', title: 'Введение' });
    expect(intro.body).toContain('Цель игры');
    expect(intro.body).toContain(map);
    expect(intro.body).not.toContain('Готов · опубликовать');
    expect(start).toMatchObject({ id: 'start', title: 'Первый матч' });
    expect(start.body).not.toContain(map);
    expect(start.body).toContain('renderer/guide/editor.webp');
    expect(start.body).toMatch(/^1\. На вкладке «Команды»/);
    expect(start.body.indexOf('Готов · опубликовать')).toBeGreaterThan(0);
    expect(start.body.indexOf('Готов · опубликовать')).toBeLessThan(start.body.indexOf('!['));
  });
});

function readGuide(game: string) {
  return readFileSync(new URL(`../../../games/${game}/player_guide_ru.md`, import.meta.url), 'utf8');
}
