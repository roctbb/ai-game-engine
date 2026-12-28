import type { Point, Turn } from './runChecks';
import { coords, diagnose, same } from './replay';

import type { CheckUI } from 'virtual:arena-turn-catalog';

type Input = Record<string, unknown>;
const at = (data: Input, key: string, point: string) => (data[key] as Input | undefined)?.[point];
const positions = (data: Input, key?: string) =>
  Object.entries((key && data[key] as Record<string, Point>) || {});

const vectors: Record<string, Point> = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };
const coordKey = (p: Point) => '(' + p.join(', ') + ')';
export function inspect(turn: Turn, p: Point, before: boolean, ui: CheckUI) {
  const prior = before || !turn.after;
  const board = prior ? turn.before : turn.after!;
  const [x, y] = p,
    cell = board[x]?.[y];
  const input = (prior ? (turn.input ?? turn.state) : (turn.post ?? {})) as Input;
  const q = coordKey(p);
  const state = ui.stateName ?? 'state';
  const unit = ui.units && at(input, ui.units, q);
  const lines = [ui.grid + '[' + x + '][' + y + '] == "' + cell + '"'];
  const symbols = [cell];
  for (const [symbol, position] of positions(input, ui.hidden)) {
    if (!same(position, p)) continue;
    symbols.push(symbol);
    lines.push(state + '["' + ui.hidden + '"]["' + symbol + '"] = ' + q);
  }
  for (const symbol of symbols) {
    for (const [field, label] of Object.entries(ui.symbolFlags ?? {})) {
      const flags = input[field];
      if (Array.isArray(flags) && flags.includes(symbol)) lines.push(symbol + ' · ' + label);
    }
    for (const [field, label] of Object.entries(ui.flags?.[symbol] ?? {}))
      if (input[field]) lines.push(symbol + ' · ' + label);
  }
  if (unit && typeof unit === 'object') {
    lines.push(state + '["' + ui.units + '"][' + q + ']');
    for (const [k, v] of Object.entries(unit)) lines.push(k + ' = ' + JSON.stringify(v));
  }
  for (const key of ui.cellFields ?? []) {
    const value = at(input, key, q);
    if (value !== undefined) lines.push(state + '["' + key + '"][' + q + '] = ' + JSON.stringify(value));
  }
  for (const [key, v] of positions(input, ui.steps)) {
    if (same(v, p)) lines.push(state + '["' + ui.steps + '"]["' + key + '"] = ' + q);
  }
  return { title: ui.names?.[cell] ?? cell, lines };
}

export interface Finding {
  at: number;
  text: string;
}

export function findings(turns: Turn[], ui: CheckUI): Finding[] {
  const list: Finding[] = [];
  if (!turns.length) return list;
  const stats = diagnose(turns, ui.vectors),
    last = turns[turns.length - 1];
  if (last.error) list.push({ at: turns.length - 1, text: last.error.message.slice(0, 160) });
  if (stats.loop)
    list.push({
      at: stats.loop.first,
      text:
        'Возможный цикл на ходах ' +
        (stats.loop.first + 1) +
        '–' +
        (stats.loop.last + 1) +
        '. Повторов маршрута — ' +
        stats.loop.laps +
        '.',
    });
  const groups = new Map<string, { at: number; count: number }>();
  let wait = 0;
  const waitCommand = ui.waitCommand ?? 'stay';
  for (let i = turns.length - 1; i >= 0 && !turns[i].automatic && turns[i].command === waitCommand; i--) wait++;
  if (!last.won && wait >= 3)
    list.push({
      at: turns.length - wait,
      text: 'Бот несколько раз подряд вернул ' + waitCommand + ' (всего ' + wait + '). Проверьте условие ожидания.',
    });
  let full = 0,
    shortest = Infinity;
  for (const [atIndex, t] of turns.entries()) {
    if (!t.command || t.automatic) continue;
    const input = (t.input ?? t.state) as Input;
    const me = ui.units ? at(input, ui.units, coordKey(t.start)) as Input | undefined : undefined;
    const goal = ui.distance;
    if (goal && me?.[goal.capacity] && me[goal.count] === me[goal.capacity] && t.end && !t.points) {
      const distance = t.end.reduce((total, x, i) => total + Math.max(0, x - goal.max[i], goal.min[i] - x), 0);
      if (distance < shortest) {
        shortest = distance;
        full = 0;
      } else if (++full === goal.turns)
        list.push({ at: atIndex - goal.turns + 1, text: goal.message });
    } else {
      full = 0;
      shortest = Infinity;
    }
    const cmd = t.command;
    const restriction = ui.restricted;
    const relevant = restriction && cmd.startsWith(restriction.prefix);
    const directions = ui.vectors ?? vectors;
    const action = relevant ? cmd.slice(restriction.prefix.length) : cmd;
    const delta = Object.hasOwn(directions, action) ? directions[action] : undefined;
    let reason = ui.requirements?.find(({ prefix, field, min }) => {
      const n = me?.[field] ?? input[field];
      return cmd.startsWith(prefix) && typeof n === 'number' && n < min;
    })?.message ?? '';
    if (!reason && delta && !t.available) {
      const p: Point = [t.start[0] + delta[0], t.start[1] + delta[1]];
      const symbol = t.before[p[0]]?.[p[1]];
      const direction = ui.direction;
      if (symbol === undefined) reason = 'За этой клеткой край карты.';
      else if (ui.obstacles?.[symbol]) reason = 'В ' + coords(p) + ' ' + ui.obstacles[symbol];
      else if (relevant && at(input, restriction.field, coordKey(p)))
        reason = 'В ' + coords(p) + ' ' + restriction.message;
      else if (direction && input[direction.field] && direction.requires in input &&
          direction.commands.includes(cmd) && input[direction.field] !== cmd)
        reason = direction.message;
    }
    if (!reason && t.available === false) reason = t.note ?? 'Действие недоступно.';
    if (!reason) continue;
    const key = cmd + ' · ' + reason;
    const entry = groups.get(key) ?? { at: atIndex, count: 0 };
    entry.count++;
    groups.set(key, entry);
  }
  for (const [text, { at, count }] of [...groups].sort((a, b) => b[1].count - a[1].count).slice(0, 3))
    list.push({ at, text: (count > 1 ? count + ' × ' : '') + text });
  if (last.won && last.scenario?.shortest && turns.length > last.scenario.shortest)
    list.push({
      at: 0,
      text: 'Использовано ходов — ' + turns.length + '. Кратчайший путь — ' + last.scenario.shortest + '.',
    });
  return list;
}
