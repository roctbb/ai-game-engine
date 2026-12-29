import type { GameProfile } from './gameProfile';
import { boundedPreview, record, type ReplayRecord } from './replayInsights';

export function entrySignature(template: string, instruction = ''): string {
  const functions = Array.from(template.matchAll(/^def\s+(\w+)\s*\([^)]*\)[^\n]*/gm));
  const entry = functions.find(([, name]) => new RegExp('\\b' + name + '\\s*\\(').test(instruction))
    ?? functions[0];
  return entry?.[0].trim() ?? '';
}

/** Renderer frames are a spectator view. Only use arguments we can reconstruct for one player. */
export function inputExample(signature: string, frame: ReplayRecord, slot?: string, config?: GameProfile['reference']): ReplayRecord | null {
  const names = signature.match(/\((.*?)\)/s)?.[1].split(',').map(arg => arg.split(/[=:]/)[0].trim());
  if (!names?.length) return null;
  const positions = record(frame.positions);
  const boards = record(frame.boards);
  const view = config?.view ?? Object.keys(boards).find(key =>
    !record(positions[key]).role || record(positions[key]).role === slot);
  const position = record(view ? positions[view] : frame[config?.position ?? 'position']);
  const values: ReplayRecord = { ...frame, x: position.x, y: position.y };
  if (view) {
    values.board = boards[view] ?? frame.board;
    for (const [argument, field] of Object.entries(config?.perPlayer ?? {}))
      values[argument] = record(frame[field])[view];
    for (const [argument, field] of Object.entries(config?.equalsView ?? {}))
      if (Object.hasOwn(frame, field)) values[argument] = frame[field] === view;
  }
  for (const [argument, field] of Object.entries(config?.fields ?? {})) values[argument] = frame[field];
  if (names.some(name => values[name] == null)) return null;
  return Object.fromEntries(names.map(name => [name, values[name]]));
}

// Keep small boards complete, with one column per line. Limit arbitrarily large snapshots.
export function formatExample(data: unknown): string {
  if (!Object.keys(record(data)).length) return JSON.stringify(boundedPreview(data), null, 2);
  return Object.entries(record(data)).slice(0, 16).map(([name, value]) => {
    if (Array.isArray(value) && value.length > 0 && value.length <= 24 &&
        value.every(row => Array.isArray(row) && row.length <= 24 && row.every(Number.isFinite))) {
      return name + ' = [\n  ' + value.map(row => JSON.stringify(row)).join(',\n  ') + '\n]';
    }
    return name + ' = ' + JSON.stringify(boundedPreview(value), null, 2);
  }).join('\n');
}

export function moveExampleFor(frame: ReplayRecord, config?: GameProfile['reference']): string {
  const { x, y } = record(frame.position);
  if (typeof x !== 'number' || typeof y !== 'number' || !Array.isArray(frame.board)) return '';
  for (const [dx, dy] of config?.offsets ?? []) {
    const cell = frame.board[x + dx]?.[y + dy];
    if (typeof cell === 'number' && !config?.blocked?.includes(cell)) {
      return `Из (${x}, ${y}) ход return (${dx}, ${dy}) ведёт в (${x + dx}, ${y + dy}). На этом поле board[${x + dx}][${y + dy}] = ${cell}.`;
    }
  }
  return '';
}
