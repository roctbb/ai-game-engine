import type { Turn } from './runChecks';
import { previous, type Attempt } from './history';

export const errorLabels = {
  runtime: 'Ошибка выполнения',
  compile: 'Ошибка компиляции',
  command: 'Неверная команда',
};

export type ScenarioResult = { title: string; passed: boolean; previous?: boolean };
export type CheckAction = 'explain' | 'fix';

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
  const observation = error
    ? errorLabels[error.kind] + (error.line ? ' в строке ' + error.line : '') + '. '
    : '';
  const problem = action === 'fix'
    ? 'Покажи одну правку моего кода для этого хода. Сохрани мой замысел. Если ошибки не видно, объясни почему.'
    : action === 'explain'
      ? 'Объясни причину и результат этого хода словами, без нового кода.'
      : error ? 'Помоги найти причину.' : 'Почему мой бот вернул «' + command + '» и что произошло на карте?';
  return {
    question:
      (turn.scenario ? 'Сценарий «' + title + '», ход ' + turn.scenario.step : 'Проверка хода «' + title + '»') +
      '. ' + observation +
      problem,
    check: {
      title,
      prompt,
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
    singles.find((t) => t.error) ??
    groups.find((g) => g.last.error && !g.last.automatic)?.last ??
    unavailable ??
    singles.find((t) => t.available === false) ??
    (focus?.last.stop && !focus.last.automatic ? focus.last : undefined) ??
    (suggested && !suggested.automatic ? suggested : observed) ??
    singles[0] ??
    groups.flatMap((g) => g.turns).find((t) => !t.automatic) ??
    groups[0]?.turns[0];
  // Keep the machine-readable results independent of UI wording and question truncation.
  const scenarios = groups.map(({ last }) => ({
    title: last.title,
    passed: !last.error && !!last.won,
    previous: previous(prior, last.title)?.won,
  }));
  const summary = [
    ...singles.map(
      (t) =>
        t.title + ' — ' + (t.error ? errorLabels[t.error.kind] : t.command + (t.available ? '' : ' (недоступно)'))
    ),
    ...groups.map(({ last, turns }) => {
      const steps = turns.length - Number(!!last.error);
      const status = last.error ? 'ошибка' : last.won ? 'пройдено' : 'цель не достигнута';
      // Only the result of the same named scenario in this player's scope goes to the tutor.
      const old = previous(prior, last.title);
      const before = old ? ' (раньше ' + old.status.toLowerCase() + ', ходов ' + old.steps + ')' : '';
      return last.title + ' — ' + status + ', ходов ' + steps + before;
    }),
  ].join('\n');
  const prompt =
    'Кратко прокомментируй проверки моего черновика. Что изменилось и что проверить первым? Если видна ошибка, покажи исправление в рамках режима.\n' +
    turn.title +
    ', ход ' +
    (turn.scenario?.step ?? 1) +
    '. ' +
    (!turn.error ? (turn.stop ?? (suggested === turn ? focus?.hint?.text : '') ?? '') : '') +
    '\n' +
    summary;
  return { turn, prompt: prompt.slice(0, 1200), scenarios };
}
