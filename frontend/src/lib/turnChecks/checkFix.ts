import type { Turn as TutorTurn } from '../tutor';
import type { Layout } from './layout';
import type { Plan, Turn, runChecks } from './runChecks';
import { errorLabels } from './tutorCheck';

export type CheckReply = Pick<TutorTurn, 'answer' | 'example' | 'edit'>;
type Scenario = { index: number; title: string; passed: boolean };
export type Trial = { plan: Plan; before: string; baseline?: Scenario[] };
export type TrialResult = {
  selected: string;
  comparison?: { total: number; before: number; after: number; gained: string[]; lost: string[] };
};

// Mirrors arena_tutor.edits.inspect_edit. Only the server-checked range of this
// reply may be replayed. Never infer an edit from prose, a card or a line number.
export function previewCode(source: string, { example, edit }: CheckReply) {
  if (!edit || !example?.trim()) return null;
  const { start, end } = edit;
  const lines = source.replace(/\r\n/g, '\n').split('\n');
  const replacement = example.replace(/\r\n/g, '\n').split('\n');
  if (
    !Number.isInteger(start) || !Number.isInteger(end) || start < 1 ||
    end < start - 1 || end > lines.length || end - start >= 20 ||
    replacement.length > 20 || Array.from(example).length > 1600
  ) return null;
  const merged = [...lines.slice(0, start - 1), ...replacement, ...lines.slice(end)].join('\n');
  return merged !== lines.join('\n') && Array.from(merged).length <= 16000 ? merged : null;
}

function outcome(last: Turn) {
  const step = last.scenario ? 'Ход ' + last.scenario.step + '. ' : '';
  if (last.error) {
    const line = last.error.line ? ' в строке ' + last.error.line : '';
    return step + errorLabels[last.error.kind] + line + '. ' + last.error.message;
  }
  const action = last.automatic ? 'Автоматический ход' :
    'Команда «' + last.command + '»' + (last.available === false ? ' недоступна' : '');
  const goal = !last.scenario ? '' : last.won ? ' Цель достигнута.' : ' Цель не достигнута.';
  return step + action + '.' + goal + (last.note ? ' ' + last.note : '');
}

export function prepareTrial(turn: Turn, endings: Turn[], layout?: Layout, complete = false): Trial | undefined {
  if (turn.automatic) return;
  // Compare only a complete standard run, never a custom map or a partial history.
  const baseline = complete && !layout && endings.length && endings.every(t => t.scenario && !t.timedOut)
    ? endings.map(t => ({ index: t.scenario!.index, title: t.title, passed: !t.error && !!t.won }))
    : undefined;
  if (!turn.scenario) {
    if (turn.single === undefined) return;
    return { plan: { single: turn.single }, before: outcome(turn), baseline };
  }
  const scenario = turn.scenario.index;
  const last = endings.find((item) => item.scenario?.index === scenario);
  if (!last || (scenario < 0 && !layout)) return;
  // Snapshot the layout that produced the observed result even if the editor changes.
  const plan = layout ? { scenario: -1, layout: JSON.parse(JSON.stringify(layout)) } : { scenario };
  return { plan, before: outcome(last), baseline };
}

export async function testFix(
  runner: typeof runChecks, game: string, character: string, source: string,
  reply: CheckReply, trial: Trial, signal: AbortSignal
): Promise<TrialResult> {
  signal.throwIfAborted();
  const code = previewCode(source, reply);
  if (!code) throw new Error('Для этой версии кода нет проверенной замены.');
  let last: Turn | undefined;
  const plan: Plan = JSON.parse(JSON.stringify(trial.plan));
  const endings = new Map<number, Turn>();
  await runner(game, code, character, signal, (turn) => {
    if ('single' in plan ? turn.single === plan.single : turn.scenario?.index === plan.scenario) last = turn;
    if (trial.baseline && turn.scenario) endings.set(turn.scenario.index, turn);
  }, () => {}, () => {}, trial.baseline ? undefined : plan);
  signal.throwIfAborted();
  if (!last) throw new Error('Сценарий не вернул результат. Повторите проверку.');
  const result: TrialResult = { selected: outcome(last) };
  if (!trial.baseline || endings.size !== trial.baseline.length) return result;
  const summary = { total: endings.size, before: 0, after: 0, gained: [] as string[], lost: [] as string[] };
  for (const original of trial.baseline) {
    const end = endings.get(original.index);
    if (!end || end.timedOut || end.title !== original.title) return result;
    const passed = !end.error && !!end.won;
    if (original.passed) summary.before++;
    if (passed) summary.after++;
    if (passed !== original.passed) (passed ? summary.gained : summary.lost).push(original.title);
  }
  result.comparison = summary;
  return result;
}
