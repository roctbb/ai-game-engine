import type { Turn } from './runChecks';

export const errorLabels = {
  runtime: 'Ошибка выполнения',
  compile: 'Ошибка компиляции',
  command: 'Неверная команда',
};

export function tutorCheck(turn: Turn) {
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
  const problem = error
    ? errorLabels[error.kind] + (error.line ? ' в строке ' + error.line : '') + '. Помоги найти причину.'
    : 'Почему мой бот вернул «' + command + '» и что произошло на карте?';
  return {
    question:
      (turn.scenario ? 'Сценарий «' + title + '», ход ' + turn.scenario.step : 'Проверка хода «' + title + '»') +
      '. ' +
      problem,
    check: {
      title,
      prompt,
      start,
      state,
      before: before.map((column) => column.join('')),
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
  diagnose: (turns: Turn[]) => { at: number; text: string }[]
) {
  const groups = series.map((turns) => ({
    turns,
    last: turns[turns.length - 1],
    hint: diagnose(turns)[0],
  }));
  const failed = groups.filter((g) => !g.last.won);
  const focus = failed.find((g) => g.hint) ?? failed[0];
  const turn =
    singles.find((t) => t.error) ??
    groups.find((g) => g.last.error)?.last ??
    (focus?.last.stop && !focus.last.automatic ? focus.last : focus?.turns[focus.hint?.at ?? 0]) ??
    singles.find((t) => !t.available) ??
    singles[0] ??
    groups[0]?.turns[0];
  const summary = [
    ...singles.map(
      (t) =>
        t.title + ' — ' + (t.error ? errorLabels[t.error.kind] : t.command + (t.available ? '' : ' (недоступно)'))
    ),
    ...groups.map(
      ({ last, turns }) =>
        last.title +
        ' — ' +
        (last.error ? 'ошибка' : last.won ? 'пройдено' : 'цель не достигнута') +
        ' за ' +
        (turns.length - Number(!!last.error)) +
        ' ход.'
    ),
  ].join('\n');
  const prompt =
    'Кратко прокомментируй проверки моего черновика. Что получилось и что проверить первым? Дай одну подсказку по приложенному ходу без готового решения.\n' +
    turn.title +
    ', ход ' +
    (turn.scenario?.step ?? 1) +
    '. ' +
    (!turn.error && focus?.turns.includes(turn) ? (turn.stop ?? focus.hint?.text ?? '') : '') +
    '\n' +
    summary;
  return { turn, prompt: prompt.slice(0, 1200) };
}
