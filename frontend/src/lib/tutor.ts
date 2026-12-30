import turnCatalog from 'virtual:arena-turn-catalog';
import { pythonLanguage } from '@codemirror/lang-python';
import { classHighlighter, highlightTree } from '@lezer/highlight';
import type { TutorMode } from './api';

type Workspace = {
  lobbyId?: string; runId?: string; slot: string; character?: string;
  rulesOnly?: boolean; outsideEditor?: boolean;
};

// The browser knows which evidence is available. Only the server interprets the question.
export function tutorScope(mode: TutorMode, workspace: Workspace) {
  const { lobbyId, runId, slot, character, rulesOnly, outsideEditor } = workspace;
  const noEditor = rulesOnly || outsideEditor || slot === 'rules';
  const standalone = rulesOnly || slot === 'rules' || mode === 'reference';
  const automatic = mode === 'learn' && !!lobbyId && !runId && !rulesOnly;
  return {
    automatic, noEditor, standalone,
    plan(question: string, explicit: boolean) {
      const auto = automatic && !explicit;
      const intent = auto ? 'auto' : rulesOnly || (noEditor && !explicit) ? 'rules' : 'chat';
      const hasDraft = !runId && !standalone;
      const preview = auto && hasDraft ? { question, slot, character } : undefined;
      return { intent, hasDraft, preview };
    },
  };
}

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

// Tokenize the whole snippet so highlighting also works across Python strings.
// The wrapping indent is purely visual. Keep real line breaks for copying.
export function codeLines(text: string) {
  const lines = text.split('\n').map(line => ({
    indent: (line.match(/^\s*/)?.[0] ?? '').replace(/\t/g, '    ').length + 2,
    parts: [] as ReturnType<typeof codeParts>,
  }));
  let index = 0;
  for (const token of codeParts(text)) {
    token.text.split('\n').forEach((part, i) => {
      if (i) index++;
      if (part) lines[index].parts.push({ text: part, className: token.className });
    });
  }
  return lines;
}

export function frameIndex(frames: { tick: number }[], tick: number) {
  return frames.findIndex(frame => frame.tick === tick);
}

export function errorTick(slug: string, tick: number, frames: { tick: number }[]) {
  // Some packages record the command on the frame after its input.
  return turnCatalog.nextFrame.includes(slug) && frameIndex(frames, tick + 1) >= 0 ? tick + 1 : tick;
}
