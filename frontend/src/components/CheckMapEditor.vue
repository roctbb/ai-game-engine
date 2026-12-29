<template>
  <div class="designer">
    <section>
      <h3>Своя карта</h3>
      <p v-if="schema.hint">{{ schema.hint }}</p>
      <label>Что поставить
        <select v-model="tool" class="form-select form-select-sm">
          <option v-for="(actor, i) in schema.actors" :key="i" :value="'actor:' + i">
            {{ actor.symbol }} · {{ actor.label }} {{ i === own ? '(ваш)' : actor.enemy ? '(соперник)' : '' }}
          </option>
          <option v-for="layer in schema.layers" :key="layer.key" :value="layer.key">{{ layer.label }}</option>
          <option value="erase">Ластик</option>
        </select>
      </label>
      <label v-for="field in fields" :key="field.key">{{ field.label }}
        <select v-model.number="map[field.key]" class="form-select form-select-sm">
          <option v-for="n in field.values" :key="n" :value="n">{{ field.options?.[n] ?? n }}</option>
        </select>
      </label>
      <div role="status">{{ issue || message || (own >= 0 ? 'Ваш бот в синей рамке.' : '') }}</div>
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
              mine: own >= 0 && same(map.players[own], cell.p),
              enemy: cell.enemy,
            }"
            :data-tile="tiles?.[cell.char]"
            @mouseenter="cursor = cell.p"
            @focus="activeCell = cursor = cell.p"
            @keydown="stepCell($event, cell.p)"
            @click="draw(cell.p)"
          >
            {{ cell.char === empty ? '' : cell.char }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { controls, initial, layoutIssue, marker, paint, type EditorSchema, type Layout } from '../lib/turnChecks/layout';
import { same } from '../lib/turnChecks/replay';
import type { Point } from '../lib/turnChecks/runChecks';
const props = defineProps<{
  schema: EditorSchema; role: string; layout: Layout; names?: Record<string, string>;
  tiles?: Record<string, string>; empty?: string;
}>();
const emit = defineEmits<{ play: [Layout]; edit: [Layout] }>();
const { schema } = props;
const fields = controls(schema, props.role);
const own = schema.actors.findIndex(actor => !actor.enemy && actor.role === props.role);
const map = ref<Layout>(JSON.parse(JSON.stringify(props.layout)));
const width = schema.terrain[0].length;
const zoom = ref(false),
  tool = ref(own === -1 ? 'erase' : 'actor:' + own),
  message = ref(''),
  cursor = ref<Point>(map.value.players[own] ?? [0, 0]);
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
  message.value = paint(map.value, schema, tool.value, point);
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
  const name = hero < 0 ? props.names?.[char] ?? char : schema.actors[hero].label + (hero === own ? ' · ваш' : schema.actors[hero].enemy ? ' · соперник' : ' · союзник');
  return '(' + p.join(', ') + ') · ' + name;
}
const cursorLabel = computed(() => cellName(cursor.value, marker(map.value, schema, cursor.value)));
function reset() {
  map.value = initial(schema);
  message.value = '';
}
const issue = computed(() => layoutIssue(map.value, schema));
const cells = computed(() =>
  Array.from({ length: width * schema.terrain.length }, (_, i) => {
    const p: Point = [i % width, Math.floor(i / width)];
    const char = marker(map.value, schema, p);
    return { p, char, label: cellName(p, char), enemy: schema.actors[map.value.players.findIndex(q => same(q, p))]?.enemy };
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
.grid button[data-tile='green'] {
  background: #9cd8b2;
}
.grid button[data-tile='gold'] {
  background: #ffde92;
}
.grid button:is([data-tile='ice'], [data-tile='water']) {
  background: #99d9ff;
}
.grid button[data-tile='base'] {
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
