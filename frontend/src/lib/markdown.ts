// A leading emoji is decoration. Keep variation selectors, skin tones and joined
// glyphs (e.g. 🧑‍🎄) together so the gap does not depend on the platform's font.
export function splitHeading(title: string): { icon?: string; title: string } {
  const icon = /^\p{Extended_Pictographic}[\p{Extended_Pictographic}\p{Emoji_Modifier}\uFE0F\u200D]*/u.exec(title)?.[0];
  if (!icon || icon === title) return { title };
  return { icon, title: title.slice(icon.length).trimStart() };
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

// A guide can reference raster assets in its own renderer directory.
// Keep relative paths valid in the source repository and resolve them only for display.
function gameImage(value: string, slug?: string) {
  if (!slug || !/^[\w-]+$/.test(slug)) return;
  const match = /^!\[([^\]\n]*)\]\((?:\.{1,2}\/)?(renderer\/(?:[\w-]+\/)*[\w-]+\.(?:webp|png|jpe?g))\)/.exec(
    value,
  );
  if (!match) return;
  const caption = escapeHtml(match[1]);
  const src = '/api/v1/renderers/' + slug + '/' + match[2];
  return {
    length: match[0].length,
    caption,
    src,
    tag: '<img loading="lazy" decoding="async" src="' + src + '" alt="' + caption + '">',
  };
}

function renderCell(value: string, slug?: string): string {
  const icon = gameImage(value, slug);
  if (!icon) return renderInline(value);
  const label = renderInline(value.slice(icon.length).trimStart());
  return '<span class="md-icon-label">' + icon.tag + '<span>' + label + '</span></span>';
}

function renderInline(value: string): string {
  const codePlaceholders: string[] = [];
  let html = escapeHtml(value).replace(/`([^`]+)`/g, (_match, code: string) => {
    const token = `@@CODE${codePlaceholders.length}@@`;
    codePlaceholders.push(`<code>${code}</code>`);
    return token;
  });

  html = html
    .replace(
      /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>',
    )
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>');

  for (const [index, code] of codePlaceholders.entries()) {
    html = html.replaceAll(`@@CODE${index}@@`, code);
  }
  return html;
}

// A delimiter row distinguishes a table from a sentence or a bitwise OR.
function tableCells(line: string): string[] {
  const text = line
    .trim()
    .replace(/^\|/, '')
    .replace(/(?<!\\)\|$/, '');
  return text.split(/(?<!\\)\|/).map((s) => s.trim().replaceAll('\\|', '|'));
}

function tableAt(lines: string[], start: number, slug?: string) {
  if (!lines[start].includes('|') || !lines[start + 1]?.includes('|')) return;
  const separators = tableCells(lines[start + 1]);
  if (!separators.every((s) => /^:?-+:?$/.test(s))) return;
  const headings = tableCells(lines[start]);
  if (headings.length !== separators.length) return;
  const row = (cells: string[], heading = false) => {
    const tag = heading ? 'th' : 'td';
    return (
      '<tr>' +
      separators
        .map((bar, i) => {
          const align = bar.endsWith(':') ? (bar.startsWith(':') ? 'center' : 'right') : 'left';
          return `<${tag}${heading ? ' scope="col"' : ''} class="md-${align}">${renderCell(cells[i] ?? '', slug)}</${tag}>`;
        })
        .join('') +
      '</tr>'
    );
  };
  let end = start + 2;
  const rows: string[] = [];
  while (lines[end]?.includes('|') && !lines[end].trimStart().startsWith('```')) {
    rows.push(row(tableCells(lines[end++])));
  }
  return {
    end,
    html:
      '<div class="md-table"><table><thead>' +
      row(headings, true) +
      '</thead><tbody>' +
      rows.join('') +
      '</tbody></table></div>',
  };
}

export interface CoordinateGrid {
  rows: string[];
  x: number;
  y: number;
  image?: string;
  checks?: { symbols: string; expression: string }[];
}

// Expressions are lesson text. Only substitute the selected coordinates, never execute guide content.
export function gridChecks(grid: CoordinateGrid, x: number, y: number) {
  return (grid.checks ?? []).map(({ symbols, expression }) => ({
    expression: expression
      .replaceAll('{pos}', `(${x}, ${y})`)
      .replaceAll('{x}', String(x))
      .replaceAll('{y}', String(y)),
    result: symbols.includes(grid.rows[y][x]),
  }));
}

export type MarkdownBlock = { html: string } | { grid: CoordinateGrid } | { json: string };

export function markdownBlocks(source: string, slug?: string): MarkdownBlock[] {
  const parts: MarkdownBlock[] = [];
  const append = (text: string) => {
    if (text.trim()) parts.push({ html: renderMarkdown(text, slug) });
  };
  // Only enhance top-level fences. Keep malformed examples as plain code.
  const text = source.replace(/\r\n/g, '\n');
  let from = 0;
  for (const match of text.matchAll(/^```([^\n]*)\n([\s\S]*?)^```[ \t]*$/gm)) {
    if (match[1].trim() === 'json' && match[2].trimEnd().split('\n').length > 20) {
      const json = match[2].trimEnd();
      try {
        JSON.parse(json);
      } catch {
        continue;
      }
      append(text.slice(from, match.index));
      parts.push({ json });
      from = match.index! + match[0].length;
      continue;
    }
    const focus = /^grid(?:\s+\((\d+),\s*(\d+)\))?$/.exec(match[1].trim());
    if (!focus) continue;
    const [diagram, ...examples] = match[2].trimEnd().split(/\n[ \t]*\n/);
    const rows = diagram.split('\n');
    const x = Number(focus[1] ?? 0),
      y = Number(focus[2] ?? 0);
    const width = rows[0].length;
    if (
      x >= width ||
      y >= rows.length ||
      width * rows.length > 4096 ||
      !rows.every((row) => row.length === width && /^[!-~]+$/.test(row))
    )
      continue;
    const grid: CoordinateGrid = { rows, x, y };
    // An optional last paragraph supplies a screenshot of this exact grid.
    // The exercise also works in contexts without a game or an available image.
    const illustration = examples.at(-1);
    if (illustration && /^!\[[^\]\n]*\]\([^)\n]+\)$/.test(illustration)) {
      examples.pop();
      const image = gameImage(illustration, slug);
      if (image?.length === illustration.length) grid.image = image.src;
    }
    if (examples.length) {
      const checks = examples
        .join('\n')
        .split('\n')
        .map((line) => /^([!-~]+)\s+(.+)$/.exec(line));
      if (
        !checks.every(
          (check) =>
            check && (check[2].includes('{pos}') || (check[2].includes('{y}') && check[2].includes('{x}'))),
        )
      )
        continue;
      grid.checks = checks.map((check) => ({ symbols: check![1], expression: check![2] }));
    }
    append(text.slice(from, match.index));
    parts.push({ grid });
    from = match.index! + match[0].length;
  }
  append(text.slice(from));
  return parts;
}

export function renderMarkdown(source: string, slug?: string): string {
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const blocks: string[] = [];
  let paragraph: string[] = [];
  let listItems: string[] = [];
  let listTag: 'ul' | 'ol' = 'ul';
  let codeLines: string[] = [];
  let inCodeBlock = false;

  const flushParagraph = (): void => {
    if (!paragraph.length) return;
    blocks.push(`<p>${renderInline(paragraph.join(' '))}</p>`);
    paragraph = [];
  };

  const flushList = (): void => {
    if (!listItems.length) return;
    blocks.push(
      `<${listTag}>${listItems.map((item) => `<li>${renderInline(item)}</li>`).join('')}</${listTag}>`,
    );
    listItems = [];
    listTag = 'ul';
  };

  const flushCode = (): void => {
    blocks.push(`<pre><code>${escapeHtml(codeLines.join('\n'))}</code></pre>`);
    codeLines = [];
  };

  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i];
    const line = rawLine.trimEnd();
    if (line.trim().startsWith('```')) {
      if (inCodeBlock) {
        flushCode();
        inCodeBlock = false;
      } else {
        flushParagraph();
        flushList();
        inCodeBlock = true;
      }
      continue;
    }

    if (inCodeBlock) {
      codeLines.push(rawLine);
      continue;
    }

    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }

    const image = gameImage(line, slug);
    if (image && image.length === line.length) {
      flushParagraph();
      flushList();
      blocks.push(
        '<figure class="md-figure"><button type="button" aria-haspopup="dialog">' +
          image.tag +
          '<span>Увеличить</span></button>' +
          (image.caption ? '<figcaption>' + image.caption + '</figcaption>' : '') +
          '</figure>',
      );
      continue;
    }

    const table = tableAt(lines, i, slug);
    if (table) {
      flushParagraph();
      flushList();
      blocks.push(table.html);
      i = table.end - 1;
      continue;
    }

    const heading = /^(#{1,4})\s+(.+)$/.exec(line);
    if (heading) {
      flushParagraph();
      flushList();
      const level = heading[1].length;
      const { icon, title } = splitHeading(heading[2]);
      const prefix = icon ? `<span class="md-heading-icon" aria-hidden="true">${escapeHtml(icon)}</span> ` : '';
      blocks.push(`<h${level}>${prefix}${renderInline(title)}</h${level}>`);
      continue;
    }

    const unorderedListItem = /^[-*]\s+(.+)$/.exec(line);
    if (unorderedListItem) {
      flushParagraph();
      if (listItems.length && listTag !== 'ul') flushList();
      listTag = 'ul';
      listItems.push(unorderedListItem[1]);
      continue;
    }

    const orderedListItem = /^\d+\.\s+(.+)$/.exec(line);
    if (orderedListItem) {
      flushParagraph();
      if (listItems.length && listTag !== 'ol') flushList();
      listTag = 'ol';
      listItems.push(orderedListItem[1]);
      continue;
    }

    flushList();
    paragraph.push(line.trim());
  }

  if (inCodeBlock) flushCode();
  flushParagraph();
  flushList();
  return blocks.join('');
}
