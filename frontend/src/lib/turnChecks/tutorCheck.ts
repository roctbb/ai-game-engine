import type { Turn } from './runChecks';
import { previous, type Attempt } from './history';

export const errorLabels = {
  runtime: 'Ошибка выполнения',
  compile: 'Ошибка компиляции',
  command: 'Неверная команда',
};

export type ScenarioResult = { title: string; passed: boolean; previous?: boolean };
export type CheckAction = 'explain' | 'fix';

export function checkQuestion(turn: Turn, action?: CheckAction) {
  const { title, scenario, error } = turn;
  const subject = scenario ? 'сценарий «' + title + '», ход ' + scenario.step : 'проверку «' + title + '»';
  const line = error?.line ? ' в строке ' + error.line : '';
  if (action === 'fix') {
    const where = scenario ? 'сценария «' + title + '», ход ' + scenario.step : 'проверки «' + title + '»';
    return 'Покажи одну правку' + line + ' для ' + where + '. Сохрани мою идею.';
  }
  if (action === 'explain') return 'Объясни ' + subject + ' без нового кода.';
  const question = error
    ? 'Почему возникла ошибка' + line + '?'
    : 'Почему бот вернул «' + turn.command + '» и что произошло на карте?';
  return 'Разбери ' + subject + '. ' + question;
}

export function tutorCheck(turn: Turn, scenarios?: ScenarioResult[], action?: CheckAction) {
  const {
    title,
    prompt,
    start,
    before,
    state,
    logs,
    error,
    command,
    available,
    end,
    target,
    after,
    note,
    points,
  } = turn;
  return {
    question: checkQuestion(turn, action),
    check: {
      title,
      prompt,
      ...(turn.scenario ? { turn_number: turn.scenario.step } : {}),
      start,
      state,
      before: before.map((column) => column.join('')),
      ...(action ? { action } : {}),
      ...(scenarios ? { scenarios } : {}),
      logs: logs?.slice(-4),
      ...(error
        ? { error }
        : {
            move: {
              command,
              available,
              end,
              target,
              note,
              points,
              after: after?.map((column) => column.join('')),
            },
          }),
    },
  };
}

export function reviewContext(
  singles: Turn[],
  series: Turn[][],
  diagnose: (turns: Turn[]) => { at: number; text: string }[],
  prior: Attempt[] = []
) {
  const groups = series.filter((turns) => turns.length).map((turns) => ({
    turns,
    last: turns[turns.length - 1],
    hint: diagnose(turns)[0],
  }));
  const failed = groups.filter((g) => !g.last.won);
  const unavailable = failed.flatMap((g) => g.turns).find((t) => !t.automatic && t.available === false);
  const focus = failed.find((g) => g.hint && !g.turns[g.hint.at]?.automatic) ?? failed[0];
  // An automatic continuation has no bot call to explain. Keep a real turn even
  // when the final step of the scenario or the suggested frame is automatic.
  const observed = focus?.turns.find((t) => !t.automatic);
  const suggested = focus?.hint && focus.turns[focus.hint.at];
  const turn =
    singles.find((t) => t.error && !t.automatic) ??
    groups.find((g) => g.last.error && !g.last.automatic)?.last ??
    unavailable ??
    singles.find((t) => !t.automatic && t.available === false) ??
    (focus?.last.stop && !focus.last.automatic ? focus.last : undefined) ??
    (suggested && !suggested.automatic ? suggested : observed) ??
    singles.find((t) => !t.automatic) ??
    groups.flatMap((g) => g.turns).find((t) => !t.automatic);
  // Keep the machine-readable results independent of UI wording and question truncation.
  const scenarios = groups.slice(0, 64).map(({ last }) => ({
    title: last.title,
    passed: !last.error && !!last.won,
    previous: previous(prior, last.title)?.won,
  }));
  return { turn, scenarios };
}
