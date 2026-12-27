import type { Point } from './runChecks';
import { same } from './replay';

export interface Layout {
  players: Point[];
  trees: Point[];
  blocks: Point[];
  giftsAt: Point[];
  gifts: number;
  ammo: number;
  snow: number;
  limit: number;
}

export const roles = (forest: boolean) => (forest ? ['deer', 'elf', 'grinch'] : ['elf', 'gunner', 'snowman']);
export const symbols = (forest: boolean) => (forest ? 'DEGDEG' : 'EGSegs');

export function initial(forest: boolean): Layout {
  return {
    players: forest
      ? [
          [5, 3],
          [2, 3],
          [3, 3],
          [29, 30],
          [30, 29],
          [29, 29],
        ]
      : [
          [10, 15],
          [10, 16],
          [7, 15],
          [10, 1],
          [10, 0],
          [7, 1],
        ],
    trees: [],
    blocks: [],
    giftsAt: forest ? [[9, 3]] : [[2, 9]],
    gifts: 0,
    ammo: 0,
    snow: 16,
    limit: 10,
  };
}

export function land(forest: boolean, [x, y]: Point) {
  if (forest) {
    if (x === 16 && y === 16) return 'T';
    for (const home of [2, 30]) {
      if (x === home && y === home) return 'H';
      if (Math.max(Math.abs(x - home), Math.abs(y - home)) <= 1) return 'b';
    }
    return '.';
  }
  if (y === 0 || y === 16) return '·';
  if (y === 1 || y === 15) return 'b';
  return (x === 10 ? y >= 7 && y <= 9 : y === (x < 10 ? 9 : 7)) ? '~' : '.';
}
export const side = ([x, y]: Point) => (y < (x < 10 ? 9 : 7) ? 1 : 0);

export function marker(map: Layout, forest: boolean, p: Point) {
  const has = (cells: Point[]) => cells.some((q) => same(q, p));
  const hero = map.players.findIndex((q) => same(q, p));
  if (hero >= 0) return symbols(forest)[hero];
  if (has(map.trees)) return forest ? '#' : 'T';
  if (has(map.blocks)) return forest ? '3' : side(p) ? 'w' : 'W';
  if (has(map.giftsAt) && (forest || !map.gifts)) return forest ? '*' : 'P';
  return land(forest, p);
}

// Mutate only after validating the edit. The preview and the worker share the same coordinates.
export function paint(map: Layout, forest: boolean, tool: string, p: Point): string {
  const tile = land(forest, p);
  const [x, y] = p;
  const occupied = map.players.findIndex((q) => same(q, p));
  if (occupied >= 0) return 'Чтобы передвинуть героя, выберите его и нажмите на свободную клетку.';
  if (tile === 'H' || tile === 'T') return 'Домики и центральная ёлка остаются на месте.';
  const remove = (cells: Point[]) => cells.filter((q) => !same(p, q));
  if (tool.startsWith('hero')) {
    const n = Number(tool.slice(4));
    if (!forest) {
      if (n % 3 === 1) {
        if (y !== (n === 1 ? 16 : 0)) return 'Гринч перемещается только по своей задней линии.';
      } else if (tile === '~' || tile === '·' || side(p) !== Math.floor(n / 3))
        return 'Выберите сушу на своей стороне реки.';
      if (map.gifts === Math.floor(n / 3) + 1 && n % 3 === 0 && tile === 'b')
        return 'Эльф с подарком начинает вне базы.';
    }
    if (marker(map, forest, p) !== tile) return 'Сначала освободите клетку ластиком.';
    map.players[n] = [x, y];
    return '';
  }
  if (tool !== 'erase' && tile !== '.' && !(tool === 'gift' && tile === '~'))
    return 'Клетка занята базой, рекой или задней линией.';
  if (!forest && tool === 'block' && remove(map.blocks).filter((q) => side(p) === side(q)).length >= 2)
    return 'На каждом берегу может быть только два блока.';
  if (forest && tool === 'block' && Math.max(Math.abs(x - 16), Math.abs(y - 16)) <= 3)
    return 'На центральной поляне нельзя ставить сугроб.';
  if (!forest && tool !== 'gift' && !map.gifts && !remove(map.giftsAt).length)
    return 'В игре один подарок. Выберите «Подарок» и укажите его новое место.';
  map.trees = remove(map.trees);
  map.blocks = remove(map.blocks);
  map.giftsAt = remove(map.giftsAt);
  if (tool === 'gift') {
    if (!forest) {
      map.giftsAt = [];
      map.gifts = 0;
    }
    map.giftsAt.push(p);
  } else if (tool === 'tree') map.trees.push(p);
  else if (tool === 'block') map.blocks.push(p);
  return '';
}
