import { pythonLanguage } from '@codemirror/lang-python';
import { classHighlighter, highlightTree } from '@lezer/highlight';

export interface Turn {
  question: string; answer: string; line: number | null; guided: boolean; example: string | null;
  character: string | null; slot: string; run_id: string | null; tick: number | null; created_at: string;
  request_id: string; focus_lines?: number[];
  sources?: string[];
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
  // The forest reports errors at input time and saves the command on the next frame.
  return slug === 'enchanted_forest_v1' && frameIndex(frames, tick + 1) >= 0 ? tick + 1 : tick;
}
