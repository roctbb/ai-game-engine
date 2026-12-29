import type { Point } from './runChecks';
import { same } from './replay';

// Layout keys are part of the package's setup_custom contract. The editor only
// interprets point layers, numeric options and the player's ordered positions.
export type Layout = { players: Point[]; [key: string]: Point[] | number };
type Condition = { field: string; value: number };
interface Actor {
  role: string; symbol: string; label: string; enemy?: boolean;
  zone?: string; tiles?: string; message?: string;
  forbid?: Condition & { tiles: string; message: string };
}
interface Layer {
  key: string; label: string; symbol: string; tiles: string;
  zoneSymbols?: Record<string, string>; maxPerZone?: number; forbiddenZones?: string;
  message?: string; unique?: boolean; visibleWhen?: Condition; required?: string;
}
interface Field {
  key: string; label: string; max?: number; maxByRole?: Record<string, number>;
  options?: string[]; values?: number[];
}
export interface EditorSchema {
  initial: Layout; actors: Actor[]; layers: Layer[]; fields: Field[];
  terrain: string[]; zones?: string[]; hint?: string; fixed?: string; fixedMessage?: string;
}

export const initial = (schema?: EditorSchema): Layout =>
  schema ? JSON.parse(JSON.stringify(schema.initial)) : { players: [] };
const terrain = (schema: EditorSchema, [x, y]: Point) => schema.terrain[y]?.[x];
const zone = (schema: EditorSchema, [x, y]: Point) => schema.zones?.[y]?.[x] ?? '';
const active = (map: Layout, when?: Condition) => !when || map[when.field] === when.value;
const cells = (map: Layout, layer: Layer) => map[layer.key] as Point[];
const occupied = (map: Layout, p: Point) => map.players.findIndex(q => same(p, q));

export function controls(schema: EditorSchema, role: string) {
  return schema.fields.flatMap(field => {
    const max = field.maxByRole?.[role] ?? field.max;
    const values = field.values ?? field.options?.map((_, i) => i) ??
      (Number.isInteger(max) ? Array.from({ length: max! + 1 }, (_, i) => i) : []);
    return values.length ? [{ ...field, values }] : [];
  });
}

export function marker(map: Layout, schema: EditorSchema, p: Point) {
  const actor = schema.actors[occupied(map, p)];
  if (actor) return actor.symbol;
  const layer = schema.layers.find(l => active(map, l.visibleWhen) && cells(map, l).some(q => same(q, p)));
  return layer ? layer.zoneSymbols?.[zone(schema, p)] ?? layer.symbol : terrain(schema, p);
}

function placement(map: Layout, schema: EditorSchema, actor: Actor, p: Point) {
  const tile = terrain(schema, p);
  if ((actor.zone !== undefined && actor.zone !== zone(schema, p)) || (actor.tiles && !actor.tiles.includes(tile)))
    return actor.message ?? 'Выберите другую клетку.';
  if (actor.forbid?.tiles.includes(tile) && active(map, actor.forbid)) return actor.forbid.message;
  return '';
}

export function layoutIssue(map: Layout, schema: EditorSchema) {
  for (const [i, actor] of schema.actors.entries()) {
    const issue = placement(map, schema, actor, map.players[i]);
    if (issue) return issue;
  }
  for (const layer of schema.layers) {
    if (!layer.required || !active(map, layer.visibleWhen)) continue;
    const at = cells(map, layer)[0];
    if (!at || occupied(map, at) >= 0) return layer.required;
  }
  return '';
}

export function paint(map: Layout, schema: EditorSchema, tool: string, p: Point): string {
  const tile = terrain(schema, p);
  if (tile === undefined) return 'Клетка за пределами карты.';
  if (occupied(map, p) >= 0) return 'Чтобы передвинуть бота, выберите его и нажмите на свободную клетку.';
  if (schema.fixed?.includes(tile)) return schema.fixedMessage ?? 'Эту клетку нельзя изменить.';
  if (tool.startsWith('actor:')) {
    const index = Number(tool.slice(6));
    const actor = schema.actors[index];
    if (!actor) return 'Выберите участника.';
    const issue = placement(map, schema, actor, p);
    if (issue) return issue;
    if (marker(map, schema, p) !== tile) return 'Сначала освободите клетку ластиком.';
    map.players[index] = [...p];
    return '';
  }
  const layer = schema.layers.find(l => l.key === tool);
  if (!layer && tool !== 'erase') return 'Выберите инструмент.';
  const group = zone(schema, p);
  const remaining = (l: Layer) => cells(map, l).filter(q => !same(p, q));
  if (layer) {
    if (!layer.tiles.includes(tile)) return 'Здесь нельзя поставить этот объект.';
    if ((group && layer.forbiddenZones?.includes(group)) ||
        (layer.maxPerZone && remaining(layer).filter(q => zone(schema, q) === group).length >= layer.maxPerZone))
      return layer.message ?? 'Выберите другую клетку.';
  }
  for (const other of schema.layers) {
    if (other !== layer && other.required && active(map, other.visibleWhen) && !remaining(other).length)
      return other.required;
  }
  // Validate the entire edit before changing any layer, including hidden ones.
  for (const other of schema.layers) map[other.key] = remaining(other);
  if (layer) {
    if (layer.visibleWhen) map[layer.visibleWhen.field] = layer.visibleWhen.value;
    if (layer.unique) map[layer.key] = [];
    cells(map, layer).push([...p]);
  }
  return '';
}
