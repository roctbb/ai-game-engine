import { prepareTrial } from './checkFix';
import type { Layout } from './layout';
import type { Turn } from './runChecks';
import { checkQuestion, tutorCheck, type ScenarioResult } from './tutorCheck';

// Retain only the whitelisted fields of one observed turn, never the worker's input/post
// snapshots or the whole replay. This value lives only as long as the editor's draft.
export function checkContext(game: string, turn: Turn, endings: Turn[], options: {
  scenarios?: ScenarioResult[]; layout?: Layout; complete: boolean;
}) {
  const { question, check } = tutorCheck(turn, options.scenarios);
  return {
    game, question, check,
    fixQuestion: checkQuestion(turn, 'fix'),
    trial: prepareTrial(turn, endings, options.layout, options.complete),
  };
}
export type CheckContext = ReturnType<typeof checkContext>;

export function chatCheck(context: CheckContext, request: 'ask' | 'fix' | 'context') {
  const { check } = context;
  if (request === 'ask') return check;
  // A fix is for this exact frame, not another review of the entire suite.
  if (request === 'fix') return { ...check, action: request, scenarios: undefined };
  // No print output on ordinary editor questions. Arena validates against the
  // same game schema, then sends only a short summary to the model.
  return { ...check, action: request, logs: undefined };
}
