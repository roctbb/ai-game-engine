import { countWord } from './countWord';
import type { GameDto, SingleTaskCatalogItemDto } from './api';

export const LEARNING_SECTION_ORDER = [
  'Условия и выбор',
  'Циклы и повторения',
  'Строки и коды',
  'Счетчики и ресурсы',
  'Списки и цели',
  'Матрицы и координаты',
  'Режимы поведения',
  'Симуляции мира',
  'Жадные стратегии',
  'Поиск пути BFS',
  'Состояния: время, ключи, ресурсы',
  'Динамическое программирование',
  'Логические головоломки',
  'Соревновательные стратегии',
  'Технические шаблоны',
] as const;

const SECTION_DESCRIPTIONS: Record<string, string> = {
  'Условия и выбор': 'if, elif, else, сравнения и логические выражения',
  'Циклы и повторения': 'for, while, повторение действий и остановка по условию',
  'Строки и коды': 'команды из текста, шифры, пароли и перебор символов',
  'Счетчики и ресурсы': 'очки, здоровье, вместимость, батарейка и другие переменные',
  'Списки и цели': 'перебор объектов, фильтрация, минимум, максимум и выбор цели',
  'Матрицы и координаты': 'board[x][y], соседи клетки, вложенные циклы и подсчет',
  'Режимы поведения': 'простые состояния бота: патруль, атака, защита, отдых и возврат',
  'Симуляции мира': 'пошаговое обновление карты и простая физика',
  'Жадные стратегии': 'выбор лучшего действия прямо сейчас и пересчет цели',
  'Поиск пути BFS': 'очередь, достижимость, восстановление маршрута и лабиринты',
  'Состояния: время, ключи, ресурсы': 'BFS с дополнительными параметрами: ход, запас, ключи, режимы',
  'Динамическое программирование': 'оптимальный результат по клеткам или состояниям',
  'Логические головоломки': 'правила, выводы, ограничения и проверка вариантов',
  'Соревновательные стратегии': 'боты против ботов, риск, блокировка и оценка соперника',
  'Технические шаблоны': 'служебные пакеты для разработки новых игр',
};

export function sectionOrder(section: string): number {
  const index = LEARNING_SECTION_ORDER.indexOf(section as (typeof LEARNING_SECTION_ORDER)[number]);
  return index >= 0 ? index : 100;
}

export function sectionDescription(section: string): string {
  return SECTION_DESCRIPTIONS[section] ?? 'учебные задачи этого раздела';
}

export function difficultyOrder(difficulty: string): number {
  const order: Record<string, number> = {
    easy: 1,
    medium: 2,
    hard: 3,
  };
  return order[difficulty] ?? 50;
}

export function difficultyLabel(difficulty: string | null): string {
  const labels: Record<string, string> = {
    easy: 'легкая',
    medium: 'средняя',
    hard: 'сложная',
  };
  return labels[difficulty ?? ''] ?? difficulty ?? '';
}

export function taskCount(total: number) {
  return total + ' ' + countWord(total, 'задача', 'задачи', 'задач');
}

type CatalogItem = Pick<SingleTaskCatalogItemDto, 'slug' | 'title' | 'learning_section' | 'topics' | 'description'>;
const normalized = (text: string) => text.toLowerCase().replaceAll('ё', 'е');

export function matchesCatalog(item: CatalogItem, query: string) {
  if (!query.trim()) return true;
  const text = normalized([item.title, item.slug, item.learning_section, item.description, ...item.topics].join(' '));
  return normalized(query.trim()).split(/\s+/).every(word => text.includes(word));
}

export function acceptsPlayers(game: Pick<GameDto, 'min_players_per_match' | 'max_players_per_match'>, players: number) {
  const minimum = game.min_players_per_match ?? 2;
  return !players || (players >= minimum && players <= (game.max_players_per_match ?? minimum));
}

export function parseTopics(text: string): string[] {
  return Array.from(new Set(text.split(/[,\n]/).map(topic => topic.trim()).filter(Boolean)));
}
