import { splitHeading } from './markdown';

interface GuideSection {
  title: string;
  icon?: string;
  body: string;
}

export interface GuidePage extends GuideSection {
  id: string;
  hints: GuideSection[];
}

// The markers are invisible in a normal Markdown reader. Unmarked guides
// keep their existing single-page layout, including the heading menu.
export function guidePages(source: string): GuidePage[] {
  if (!source.includes('<!-- page ')) return [];
  const pages: GuidePage[] = [];
  const lines = source.replace(/\r\n?/g, '\n').split('\n');
  let section: GuideSection | undefined;
  let fenced = false;
  let from = 0;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (line.startsWith('```')) fenced = !fenced;
    if (fenced) continue;
    const page = /^<!-- page ([a-z][a-z0-9_-]*) -->$/.exec(line);
    if (!page && line !== '<!-- hint -->') continue;
    const heading = page ? '## ' : '### ';
    const next = lines[i + 1]?.trim();
    if (!next?.startsWith(heading)) return [];
    if (section) section.body = lines.slice(from, i).join('\n').trim();
    const title = next.slice(heading.length).trim();
    if (page) {
      if (pages.some((p) => p.id === page[1])) return [];
      const current: GuidePage = { id: page[1], title, body: '', hints: [] };
      pages.push(current);
      section = current;
    } else {
      if (!pages.length) return [];
      section = { ...splitHeading(title), body: '' };
      pages[pages.length - 1].hints.push(section);
    }
    from = i + 2;
    i++;
  }
  if (section) section.body = lines.slice(from).join('\n').trim();
  return pages;
}
