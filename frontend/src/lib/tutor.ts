import turnCatalog from 'virtual:arena-turn-catalog';
import { pythonLanguage } from '@codemirror/lang-python';
import { classHighlighter, highlightTree } from '@lezer/highlight';

export type Edit = { start: number; end: number };
export function editLabel({ start, end }: Edit) {
  if (end === start - 1) return 'Вставка перед строкой ' + start;
  return start === end ? 'Замена строки ' + start : 'Замена строк ' + start + '–' + end;
}

export interface Turn {
  question: string; answer: string; line: number | null; guided: boolean; example: string | null;
  character: string | null; slot: string; run_id: string | null; tick: number | null; created_at: string;
  request_id: string; focus_lines?: number[];
  sources?: string[];
  edit?: Edit | null;
}

export function codeParts(text: string) {
  const tokens: { text: string; className: string }[] = [];
  let pos = 0;
  highlightTree(pythonLanguage.parser.parse(text), classHighlighter, (from, to, className) => {
    if (from > pos) tokens.push({ text: text.slice(pos, from), className: '' });
    tokens.push({ text: text.slice(from, to), className });
    pos = to;
  });
  if (pos < text.length) tokens.push({ text: text.slice(pos), className: '' });
  return tokens;
}

export function frameIndex(frames: { tick: number }[], tick: number) {
  return frames.findIndex(frame => frame.tick === tick);
}

export function errorTick(slug: string, tick: number, frames: { tick: number }[]) {
  // Some packages record the command on the frame after its input.
  return turnCatalog.nextFrame.includes(slug) && frameIndex(frames, tick + 1) >= 0 ? tick + 1 : tick;
}
