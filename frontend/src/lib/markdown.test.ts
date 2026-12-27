import { describe, expect, it } from 'vitest';
import { gridChecks, markdownBlocks, renderMarkdown } from './markdown';

describe('examples with coordinates', () => {
  it('only attaches a local renderer image and keeps the grid usable without it', () => {
    const example = (url: string, slug?: string) =>
      markdownBlocks('```grid\nP.\n\nP field[{x}][{y}] == "P"\n\n![Кадр](' + url + ')\n```', slug);
    const path = 'renderer/guide/field.webp';
    const plain = [
      {
        grid: { rows: ['P.'], x: 0, y: 0, checks: [{ symbols: 'P', expression: 'field[{x}][{y}] == "P"' }] },
      },
    ];
    expect(example(path)).toEqual(plain);
    expect(example('https://example.org/' + path, 'demo')).toEqual(plain);
    expect(example('renderer/../field.webp', 'demo')).toEqual(plain);
    expect(example(path, 'demo')).toMatchObject([{ grid: { image: '/api/v1/renderers/demo/' + path } }]);
  });

  it('keeps content on both sides and reads the initial (x, y)', () => {
    const md = 'До\n```grid (2, 1)\n...\n..D\n```\nПосле';
    expect(markdownBlocks(md)).toEqual([
      { html: '<p>До</p>' },
      { grid: { rows: ['...', '..D'], x: 2, y: 1 } },
      { html: '<p>После</p>' },
    ]);
  });
  it('puts the row first when showing a map read in Python', () => {
    const [block] = markdownBlocks(
      '```grid (2, 1)\n..*\n..D\n\nDEG rows[{y}][{x}] in "DEG"\n* rows[{y}][{x}] == "*"\n```',
    );
    if (!('grid' in block)) throw new Error('Expected grid');
    expect(gridChecks(block.grid, 2, 1)).toEqual([
      { expression: 'rows[1][2] in "DEG"', result: true },
      { expression: 'rows[1][2] == "*"', result: false },
    ]);
    expect(gridChecks(block.grid, 2, 0).map((c) => c.result)).toEqual([false, true]);
  });

  it('shows the checks for each selected cell as text without running any code', () => {
    const source = '```grid (1, 0)\nD*.#TH\n\n*   {pos} in state["gifts"]\n#HT {pos} in state["walls"]\n```';
    const [block] = markdownBlocks(source);
    if (!('grid' in block)) throw new Error('Expected grid');
    const { grid } = block;
    expect(gridChecks(grid, 1, 0)).toEqual([
      { expression: '(1, 0) in state["gifts"]', result: true },
      { expression: '(1, 0) in state["walls"]', result: false },
    ]);
    for (const x of [0, 2]) expect(gridChecks(grid, x, 0).map((c) => c.result)).toEqual([false, false]);
    for (const x of [3, 4, 5]) expect(gridChecks(grid, x, 0).map((c) => c.result)).toEqual([false, true]);
  });
  it('substitutes column then row in list-of-columns maps with snow walls', () => {
    const [block] = markdownBlocks('```grid (2, 1)\n..#\n..3\n\n#123 field[{x}][{y}] in "#123"\n```');
    if (!('grid' in block)) throw new Error('Expected grid');
    expect(gridChecks(block.grid, 2, 1)).toEqual([{ expression: 'field[2][1] in "#123"', result: true }]);
    expect(gridChecks(block.grid, 2, 0)[0].result).toBe(true);
    expect(gridChecks(block.grid, 1, 0)[0].result).toBe(false);
  });

  it('keeps invalid grids and ordinary examples as escaped code', () => {
    for (const source of [
      'grid (8, 2)\n..',
      'grid\n..\n...',
      'grid\n..\n\n. invalid',
      'python\nprint(0)',
      'grid\n',
    ]) {
      const blocks = markdownBlocks('```' + source + '\n```');
      expect(blocks).toEqual([{ html: expect.stringContaining('<pre><code>') }]);
    }
  });
});

describe('Markdown tables in game guides', () => {
  it('renders column headers, alignment, inline formatting and escaped cells', () => {
    const html = renderMarkdown(
      '## Роли\n| Герой | Груз |\n| --- | :---: |\n| **Олень** | `2` |\n| Эльф | <тег> \\| 3 |\n\nДалее',
    );
    expect(html).toContain('<th scope="col" class="md-center">Груз</th>');
    expect(html).toContain('<strong>Олень</strong>');
    expect(html).toContain('<code>2</code>');
    expect(html).toContain('&lt;тег&gt; | 3');
    expect(html).toContain('</table></div><p>Далее</p>');
  });
  it('supports optional outer pipes and keeps code and ordinary lines intact', () => {
    expect(renderMarkdown('a | b\n---|---:\n1|2')).toContain('class="md-right">2</td>');
    expect(renderMarkdown('```\na | b\n---|---\n```')).not.toContain('<table>');
    expect(renderMarkdown('a | b\n---|---|---')).not.toContain('<table>');
    expect(renderMarkdown('x | y\nx | z')).toBe('<p>x | y x | z</p>');
  });
});

describe('illustrated player guides', () => {
  const src = 'renderer/guide/elf.webp';
  it('renders local figures, captions and icons inside a table', () => {
    const html = renderMarkdown(
      `![План <карты>](${src})\n\n| Герой |\n| --- |\n| ![](${src}) **Эльф** |`,
      'forest_v1',
    );
    expect(html).toContain('src="/api/v1/renderers/forest_v1/renderer/guide/elf.webp"');
    expect(html).toContain('<figure class="md-figure">');
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain('<figcaption>План &lt;карты&gt;</figcaption>');
    expect(html).toContain('alt="План &lt;карты&gt;"');
    expect(html.match(/<img /g)).toHaveLength(2);
    expect(html).toContain('<strong>Эльф</strong>');
    expect(html).toContain('alt=""');
  });
  it('does not request external files or interpret examples in a code block', () => {
    for (const path of [
      'https://example.com/test.png',
      '/api/v1/users/me',
      src + '.html',
      src + '/../../logo.png',
    ]) {
      expect(renderMarkdown(`![Пример](${path})`, 'forest_v1')).not.toContain('<img');
    }
    const example = '```python\n![Пример](' + src + ')\n```';
    expect(renderMarkdown(example, 'forest_v1')).not.toContain('<img');
    expect(renderMarkdown(`![Пример](${src})`, '../other')).not.toContain('<img');
  });
});

describe('JSON examples', () => {
  it('makes long valid JSON available for download without changing its contents', () => {
    const json = JSON.stringify({ field: Array(24).fill(['#', '*']), title: '<name>' }, null, 2);
    const md = 'До\n```json\n' + json + '\n```\nПосле';
    expect(markdownBlocks(md)).toEqual([{ html: '<p>До</p>' }, { json }, { html: '<p>После</p>' }]);
    for (const text of [md.replace('"<name>"', '<name>'), '```json\n{}\n```']) {
      expect(markdownBlocks(text)).toEqual([{ html: renderMarkdown(text) }]);
    }
  });
});
