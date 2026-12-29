<template>
  <figure class="example" :class="{ expanded, illustrated: grid.image, photo }">
    <img v-if="grid.image" :key="grid.image" hidden alt="" :src="grid.image" @load="checkFrame" />
    <figcaption>
      <strong v-if="grid.image && gridName" aria-live="polite">{{ gridName }}[{{ x }}][{{ y }}] → "{{ grid.rows[y][x] }}"</strong>
      <span v-else aria-live="polite">
        Клетка <strong>({{ x }}, {{ y }})</strong> · <b>{{ grid.rows[y][x] }}</b>
      </span>
      <button
        v-if="canExpand"
        type="button"
        class="btn btn-sm btn-outline-secondary"
        :aria-expanded="expanded"
        @click="toggle"
      >
        {{ expanded ? 'Вернуться к фрагменту' : 'Вся карта ' + width + ' × ' + grid.rows.length }}
      </button>
    </figcaption>
    <div v-if="available" class="view-mode" role="group" aria-label="Как показать карту">
      <button type="button" :aria-pressed="photo" @click="showFrame = true">Кадр</button>
      <button type="button" :aria-pressed="!photo" @click="showFrame = false">Буквы</button>
    </div>
    <div ref="viewport" class="grid-view">
      <table aria-label="Карта с координатами" @keydown="navigate">
        <thead>
          <tr>
            <th class="axes" aria-label="Координаты"><span>x →</span><span>y ↓</span></th>
            <th v-for="col in columns" :key="col" scope="col" :class="{ selected: x === col }">{{ col }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row">
            <th scope="row" :class="{ selected: y === row }">{{ row }}</th>
            <td v-for="col in columns" :key="col" :class="{ guide: x === col || y === row }">
              <button
                type="button"
                :aria-label="grid.rows[row][col] + ' (' + col + ', ' + row + ')'"
                :aria-pressed="x === col && y === row"
                :tabindex="x === col && y === row ? 0 : -1"
                :data-tone="photo ? undefined : palette?.[grid.rows[row][col]]"
                :data-symbol="photo ? undefined : grid.rows[row][col]"
                :style="cellImage(col, row)"
                @click="select(col, row)"
              >
                {{ photo ? '' : grid.rows[row][col] }}
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-if="checks.length" class="checks" aria-live="polite" aria-atomic="true">
      <div v-for="check in checks" :key="check.expression">
        <code>{{ check.expression }}</code>
        <strong :class="{ yes: check.result }">{{ check.result ? 'True' : 'False' }}</strong>
      </div>
    </div>
  </figure>
</template>
<script setup lang="ts">
import { gameProfile } from '../lib/gameProfile';
import { computed, nextTick, ref, watch } from 'vue';
import { gridChecks, type CoordinateGrid } from '../lib/markdown';

const props = defineProps<{ grid: CoordinateGrid; gameSlug?: string }>();
const gridName = computed(() => gameProfile(props.gameSlug).gridName);
const palette = computed(() => gameProfile(props.gameSlug).palette);
const viewport = ref<HTMLDivElement>();
const expanded = ref(false);
const x = ref(props.grid.x),
  y = ref(props.grid.y);
const checks = computed(() => gridChecks(props.grid, x.value, y.value));
const width = computed(() => props.grid.rows[0].length);
const loadedFrame = ref<string>();
const showFrame = ref(true);
const available = computed(() => !!props.grid.image && loadedFrame.value === props.grid.image);
const photo = computed(() => available.value && showFrame.value);
function checkFrame(event: Event) {
  const image = event.target as HTMLImageElement;
  if (image.naturalWidth * props.grid.rows.length === image.naturalHeight * width.value)
    loadedFrame.value = image.getAttribute('src') ?? undefined;
}
function cellImage(col: number, row: number) {
  if (!photo.value) return;
  const cols = width.value,
    height = props.grid.rows.length;
  return {
    backgroundImage: 'url("' + props.grid.image + '")',
    backgroundSize: cols * 100 + '% ' + height * 100 + '%',
    backgroundPosition:
      (col * 100) / Math.max(1, cols - 1) + '% ' + (row * 100) / Math.max(1, height - 1) + '%',
  };
}
const canExpand = computed(() => width.value > 10 || props.grid.rows.length > 7);
function range(total: number, limit: number, focus: number) {
  const size = expanded.value ? total : Math.min(total, limit);
  const start = Math.min(total - size, Math.max(0, focus - Math.floor(size / 2)));
  return Array.from({ length: size }, (_, i) => start + i);
}
const columns = computed(() => range(width.value, 10, props.grid.x));
const rows = computed(() => range(props.grid.rows.length, 7, props.grid.y));
function select(col: number, row: number) {
  x.value = col;
  y.value = row;
}
function reset() {
  expanded.value = false;
  select(props.grid.x, props.grid.y);
  viewport.value?.scrollTo(0, 0);
}
watch(() => props.grid, reset);
async function toggle() {
  if (expanded.value) return reset();
  expanded.value = true;
  if (!props.grid.image) return;
  await nextTick();
  const view = viewport.value;
  const selected = view?.querySelector<HTMLButtonElement>('[tabindex="0"]');
  if (view && selected) {
    view.scrollLeft +=
      selected.getBoundingClientRect().left - view.getBoundingClientRect().left - view.clientWidth / 2;
  }
}
async function navigate(event: KeyboardEvent) {
  const delta: Record<string, number[]> = {
    ArrowLeft: [-1, 0],
    ArrowRight: [1, 0],
    ArrowUp: [0, -1],
    ArrowDown: [0, 1],
  };
  const step = delta[event.key];
  if (!step) return;
  event.preventDefault();
  const col = x.value + step[0],
    row = y.value + step[1];
  if (!columns.value.includes(col) || !rows.value.includes(row)) return;
  select(col, row);
  await nextTick();
  viewport.value?.querySelector<HTMLButtonElement>('[tabindex="0"]')?.focus();
}
</script>
<style scoped>
.example {
  --cell: 32px;
  width: max-content;
  max-width: 100%;
  margin: 14px 0;
}
.expanded {
  --cell: 22px;
}
.illustrated {
  --cell: clamp(24px, calc((100cqw - 40px) / 10), 44px);
}
.illustrated.expanded {
  --cell: clamp(24px, calc((100cqw - 32px) / v-bind(width)), 30px);
}
.illustrated.expanded .axes {
  min-width: 30px;
}
.illustrated:not(.expanded) .grid-view {
  max-height: none;
}
.view-mode {
  display: flex;
  gap: 3px;
  padding: 3px;
  background: var(--agp-surface-soft);
  border: 1px solid var(--agp-border);
  border-radius: 9px;
  margin-bottom: 8px;
}
.view-mode button {
  flex: 1;
  border: 0;
  padding: 5px 10px;
  border-radius: 6px;
  font-weight: 600;
  font-size: 0.875rem;
  color: var(--agp-text);
  background: transparent;
}
.view-mode button[aria-pressed='true'] {
  color: white;
  background: #2456bd;
}
figcaption {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 12px;
  margin-bottom: 8px;
}
figcaption strong,
figcaption b {
  font: bold 15px monospace;
}
.checks {
  display: grid;
  gap: 5px;
  margin-top: 10px;
  font:
    13px/1.5 'JetBrains Mono',
    monospace;
}
.checks > div {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.checks code {
  overflow-wrap: anywhere;
  color: var(--agp-text);
  background: none;
  padding: 0;
  font: inherit;
}
.checks strong {
  color: var(--agp-text-muted);
}
.checks .yes {
  color: #11644b;
  background: #d3f7e9;
  border-radius: 4px;
  padding: 0 4px;
}
.grid-view {
  max-height: 65vh;
  overflow: auto;
  border: 1px solid var(--agp-border);
  border-radius: 9px;
  scroll-padding: 44px 4px 4px 44px;
}
table {
  border-collapse: separate;
  border-spacing: 0;
  font: bold 14px/1 monospace;
  text-align: center;
}
th,
td {
  padding: 0;
  min-width: var(--cell);
  height: var(--cell);
}
th {
  position: sticky;
  z-index: 1;
  background: var(--agp-surface-soft);
  color: var(--agp-text);
  font-size: 12px;
}
thead th {
  top: 0;
}
tbody th,
.axes {
  left: 0;
}
.axes {
  z-index: 2;
  min-width: 36px;
  height: 36px;
}
.axes span {
  display: block;
  line-height: 1.2;
}
.selected {
  color: white;
  background: #2456bd;
}
td button {
  display: block;
  border: 0;
  width: 100%;
  min-height: var(--cell);
  color: #17385a;
  background: #e9f5ff;
  padding: 0;
  box-shadow: inset 0 0 0 0.5px #35608028;
  font: inherit;
}
td button[data-tone='muted'] {
  color: #81a1b5;
}
td button[data-tone='blue'] {
  color: #09375e;
  background: #71d5fa;
  font-weight: 800;
}
td button[data-tone='star'] {
  color: #864000;
  background: #ffdf80;
  font-size: 1.4em;
  line-height: 0.8;
  padding-top: 0.22em;
}
.guide button {
  box-shadow:
    inset 0 0 0 80px #4785ed42,
    inset 0 0 0 0.5px #2354ad66;
}
td button[data-tone='gold'] { color: #683308; background: #ffe294; font-weight: 800; }
td button[data-tone='green'] { color: #fff; background: #27725d; }
td button[data-tone='water'] { background: #b7e5ff; color: #226186; }
td button[data-tone='danger'] { background: #fff1f0; color: #ac2917; font-weight: 800; }
td button[aria-pressed='true'] {
  background: #2456bd;
  color: #fff;
  box-shadow: none;
}
.photo td button {
  background-repeat: no-repeat;
}
.photo .guide button {
  box-shadow: inset 0 0 0 1px #2456bd77;
}
.photo td button[aria-pressed='true'] {
  box-shadow:
    inset 0 0 0 3px #1747c1,
    inset 0 0 0 4px white;
}
td button:hover,
td button:focus-visible {
  outline: 2px solid #143871;
  outline-offset: -2px;
}
@media (max-width: 510px) {
  .example {
    --cell: 24px;
  }
}
</style>
