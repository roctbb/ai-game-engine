<template>
  <div class="designer">
    <section>
      <h3>Своя карта</h3>
      <p>Выберите героя или предмет и нажмите на клетку. Остальные герои во время проверки ждут.</p>
      <label
        >Что поставить
        <select v-model="tool" class="form-select form-select-sm">
          <option v-for="(hero, i) in labels" :key="i" :value="'hero' + i">
            {{ symbols(forest)[i] }} · {{ hero }} {{ i === own ? '(ваш)' : i > 2 ? '(соперник)' : '' }}
          </option>
          <option value="tree">Дерево</option>
          <option value="gift">Подарок</option>
          <option value="block">{{ forest ? 'Сугроб соперника' : 'Блок' }}</option>
          <option value="erase">Ластик</option>
        </select>
      </label>
      <label v-if="forest && role !== 'grinch'"
        >Подарков у героя
        <select v-model.number="map.gifts" class="form-select form-select-sm">
          <option v-for="i in role === 'deer' ? 3 : 4" :key="i" :value="i - 1">{{ i - 1 }}</option>
        </select>
      </label>
      <label v-if="!forest"
        >Где подарок
        <select v-model.number="map.gifts" class="form-select form-select-sm">
          <option :value="0">На поле</option>
          <option :value="1">У нашего эльфа</option>
          <option :value="2">У соперника</option>
        </select>
      </label>
      <label v-if="!forest || role !== 'deer'"
        >Снежки {{ forest ? 'героя' : 'нашего Гринча' }}
        <select v-model.number="map.ammo" class="form-select form-select-sm">
          <option v-for="i in maxAmmo + 1" :key="i" :value="i - 1">{{ i - 1 }}</option>
        </select>
      </label>
      <label v-if="!forest"
        >Снег нашей команды
        <select v-model.number="map.snow" class="form-select form-select-sm">
          <option v-for="i in 17" :key="i" :value="i - 1">{{ i - 1 }}</option>
        </select>
      </label>
      <label
        >Ходов
        <select v-model.number="map.limit" class="form-select form-select-sm">
          <option v-for="n in [1, 5, 10, 20]" :key="n" :value="n">{{ n }}</option>
        </select>
      </label>
      <div role="status">{{ issue || message || 'Ваш герой в синей рамке.' }}</div>
      <button class="btn btn-primary" :disabled="!!issue" @click="emit('play', JSON.parse(JSON.stringify(map)))">
        Запустить на карте
      </button>
      <button class="btn btn-outline-secondary" @click="reset">Сбросить карту</button>
    </section>
    <div>
      <div class="controls">
        <button class="btn btn-sm btn-outline-secondary" @click="zoom = !zoom">
          {{ zoom ? 'Вся карта' : 'Увеличить' }}
        </button>
        <button type="button" class="btn btn-sm btn-outline-secondary" :disabled="!undoStack.length" @click="undo">Отменить изменение</button>
        <span>{{ cursorLabel }}</span>
      </div>
      <div class="scroll">
        <div class="grid" :class="{ zoom }" :style="{ '--size': width }">
          <button
            v-for="cell in cells"
            :key="cell.p.join(',')"
            :tabindex="same(activeCell, cell.p) ? 0 : -1"
            :title="cell.label"
            :aria-label="cell.label"
            :class="{
              mine: same(map.players[own], cell.p),
              enemy: map.players.slice(3).some((q) => same(q, cell.p)),
            }"
            :data-tile="cell.char"
            @mouseenter="cursor = cell.p"
            @focus="activeCell = cursor = cell.p"
            @keydown="stepCell($event, cell.p)"
            @click="draw(cell.p)"
          >
            {{ cell.char === '.' ? '' : cell.char }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { initial, land, marker, paint, roles, symbols, type Layout } from '../lib/turnChecks/layout';
import { same } from '../lib/turnChecks/replay';
import type { Point } from '../lib/turnChecks/runChecks';
const props = defineProps<{ forest: boolean; role: string; layout: Layout; names?: Record<string, string> }>();
const emit = defineEmits<{ play: [Layout]; edit: [Layout] }>();
const labels = props.forest
  ? ['Олень', 'Эльф', 'Гринч', 'Олень', 'Эльф', 'Гринч']
  : ['Эльф', 'Гринч', 'Снеговик', 'Эльф', 'Гринч', 'Снеговик'];
const own = roles(props.forest).indexOf(props.role);
const map = ref<Layout>(JSON.parse(JSON.stringify(props.layout)));
const maxAmmo = props.forest ? (props.role === 'elf' ? 3 : 10) : 2;
const width = props.forest ? 33 : 21;
const zoom = ref(false),
  tool = ref('hero' + own),
  message = ref(''),
  cursor = ref<Point>(map.value.players[own]);
const activeCell = ref<Point>(cursor.value);
const undoStack = ref<string[]>([]);
let restoring = '';
watch(() => JSON.stringify(map.value), (next, previous) => {
  if (next !== restoring) undoStack.value = [...undoStack.value.slice(-23), previous];
  restoring = '';
  emit('edit', map.value);
});
function undo() {
  const snapshot = undoStack.value.pop();
  if (!snapshot) return;
  restoring = snapshot;
  map.value = JSON.parse(snapshot);
  message.value = 'Изменение отменено.';
}
function draw(point: Point) {
  cursor.value = activeCell.value = point;
  message.value = paint(map.value, props.forest, tool.value, point);
}
function stepCell(event: KeyboardEvent, [x, y]: Point) {
  const offset: Record<string, number> = { ArrowRight: 1, ArrowLeft: -1, ArrowUp: -width, ArrowDown: width };
  if (!(event.key in offset)) return;
  event.preventDefault();
  if ((event.key === 'ArrowLeft' && !x) || (event.key === 'ArrowRight' && x === width - 1)) return;
  const grid = (event.currentTarget as HTMLElement).parentElement;
  (grid?.children[y * width + x + offset[event.key]] as HTMLElement | undefined)?.focus();
}
function cellName(p: Point, char: string) {
  const hero = map.value.players.findIndex(q => same(p, q));
  const name = hero < 0 ? props.names?.[char] ?? char : labels[hero] + (hero === own ? ' · ваш' : hero > 2 ? ' · соперник' : ' · союзник');
  return '(' + p.join(', ') + ') · ' + name;
}
const cursorLabel = computed(() => cellName(cursor.value, marker(map.value, props.forest, cursor.value)));
function reset() {
  map.value = initial(props.forest);
  message.value = '';
}
const issue = computed(() => {
  const m = map.value;
  if (props.forest) return '';
  if (m.gifts && land(false, m.players[(m.gifts - 1) * 3]) === 'b')
    return 'Переставьте эльфа с подарком за пределы базы.';
  if (!m.gifts && (!m.giftsAt.length || marker(m, false, m.giftsAt[0]) !== 'P'))
    return 'Поставьте подарок на свободную клетку.';
  return '';
});
const cells = computed(() =>
  Array.from({ length: width * (props.forest ? 33 : 17) }, (_, i) => {
    const p: Point = [i % width, Math.floor(i / width)];
    const char = marker(map.value, props.forest, p);
    return { p, char, label: cellName(p, char) };
  })
);
</script>
<style scoped>
.designer {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);
  gap: 1rem;
  font-size: 0.86rem;
}
h3 {
  font-size: 1.05rem;
}
label {
  display: block;
  margin-bottom: 0.55rem;
}
section button {
  margin: 0.5rem 0.3rem 0 0;
  font-size: 0.85rem;
}
.controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: .45rem;
  margin-bottom: 0.5rem;
}
.scroll {
  overflow: auto;
  max-height: 60vh;
}
.grid {
  display: grid;
  grid-template-columns: repeat(var(--size), 1fr);
  gap: 1px;
}
.zoom {
  min-width: calc(var(--size) * 34px);
}
.grid button {
  border: none;
  padding: 0;
  aspect-ratio: 1;
  font: bold 0.75rem monospace;
  background: #e8f0fa;
  color: #184990;
  line-height: 1;
  min-width: 0;
}
.grid button:hover,
.grid button:focus-visible {
  outline: 2px solid #ee8200;
  z-index: 1;
}
.grid button:is([data-tile='#'], [data-tile='T']) {
  background: #9cd8b2;
}
.grid button:is([data-tile='*'], [data-tile='P']) {
  background: #ffde92;
}
.grid button:is([data-tile='3'], [data-tile='W' i], [data-tile='~']) {
  background: #99d9ff;
}
.grid button[data-tile='b'] {
  background: #d7cefb;
}
.grid button.mine {
  box-shadow: inset 0 0 0 2px #255be7;
}
.grid button.enemy {
  color: #b31a32;
}
@media (max-width: 700px) {
  .designer {
    grid-template-columns: 100%;
  }
  .grid:not(.zoom) button {
    font-size: 0.55rem;
  }
}
</style>
