import type { Point, Turn } from './runChecks';

export const same = (a: Point, b: Point) => a[0] === b[0] && a[1] === b[1];
export const coords = (p: Point) => '(' + p.join(', ') + ')';
const move = /^(up|down|left|right|(?:up|down)_(?:left|right))$/;

// A single replay is always at position 0, even when it came from case 4.
export function casePosition(cases: readonly Turn[], caseId: number) {
  return Math.max(0, cases.findIndex(turn => (turn.scenario?.index ?? turn.single) === caseId));
}

export function route(turns: Turn[]): Point[] {
  const points = turns.length ? [turns[0].start] : [];
  for (const { end } of turns) {
    if (end && !same(points[points.length - 1], end)) points.push(end);
  }
  return points;
}

// Two complete laps of the same walk, with no intervening action or pickup.
// Never count deliberate waiting, automatic turns, digging or loading as a loop.
export function diagnose(turns: Turn[], vectors?: Record<string, Point>) {
  let blocked = 0;
  let loop: { first: number; last: number; period: number; laps: number } | undefined;
  let section = 0;
  for (let i = 0; i < turns.length; i++) {
    const t = turns[i];
    const command = t.command ?? '';
    const walking = !t.automatic && (vectors ? Object.hasOwn(vectors, command) : move.test(command));
    const stuck = walking && t.end && same(t.start, t.end);
    if (stuck) blocked++;
    if (!walking || !t.end || stuck || t.points || t.stop || t.won || t.progress) {
      section = i + 1;
      continue;
    }
    const length = i - section + 1;
    for (let period = 2; period * 2 <= length; period++) {
      let matched = 0;
      while (matched + period < length &&
        same(turns[i - matched].end!, turns[i - matched - period].end!)) matched++;
      const laps = 1 + Math.floor(matched / period);
      const first = i + 1 - laps * period;
      if (laps < 2 || !same(turns[first].start, t.end)) continue;
      if (!loop || period * laps > loop.period * loop.laps) loop = { first, last: i, period, laps };
      break;
    }
  }
  return { blocked, loop };
}
