<template>
  <div class="history">
    <div class="tools">
      <strong>История проверок</strong>
      <button v-if="attempts.length" class="btn btn-sm btn-outline-secondary" @click="confirm ? emit('clear') : (confirm = true)">
        {{ confirm ? 'Удалить историю героя?' : 'Очистить' }}
      </button>
    </div>
    <p v-if="!attempts.length">Здесь появятся повторы после проверки сценариев.</p>
    <template v-else>
      <p>До восьми последних запусков на этом устройстве. Код и вывод print не сохраняются.</p>
      <label
        >Сценарий
        <select class="form-select form-select-sm" v-model="title">
          <option v-for="name in titles" :key="name">{{ name }}</option>
        </select>
      </label>
      <div class="pair">
        <div v-for="(which, i) in chosen" :key="i">
          <select class="form-select form-select-sm" v-model="chosen[i]" :aria-label="'Повтор ' + (i + 1)">
            <option v-for="(item, j) in choices" :key="item.at" :value="j">
              {{ stamp(item.at) }} · {{ item.r.status }} · {{ item.r.steps }} ход.
            </option>
          </select>
          <template v-if="choices[which]">
            <div class="caption">
              Ход {{ Math.min(step + 1, choices[which].r.frames.length) }} ·
              <code>{{ frame(which).command }}</code>
            </div>
            <svg :viewBox="bounds" role="img" :aria-label="'Карта повтора ' + (i + 1)">
              <g v-for="(col, x) in frame(which).board" :key="x">
                <template v-for="(cell, y) in col.split('')" :key="y">
                  <text
                    v-if="cell !== '.'"
                    :x="x + 0.5"
                    :y="y + 0.8"
                    text-anchor="middle"
                    :fill="cell === '#' || cell === 'T' ? '#327b56' : '#164176'"
                  >
                    {{ cell }}
                  </text>
                </template>
              </g>
              <polyline :points="trail(which)" fill="none" stroke="#00967e" stroke-width=".2" />
              <rect
                :x="frame(which).end[0]"
                :y="frame(which).end[1]"
                width="1"
                height="1"
                stroke="#db5900"
                stroke-width=".16"
                fill="none"
              />
            </svg>
            <small>{{ frame(which).note }}</small>
          </template>
        </div>
      </div>
      <TurnPlayback
        v-if="length"
        :key="title + chosen.join('-')"
        :count="length"
        :step="step"
        @change="step = $event"
      />
      <button v-if="choices.length === 1" type="button" class="btn btn-sm btn-outline-primary" @click="emit('repeat', title)">
        Повторить для сравнения
      </button>
      <small v-else>Ползунок управляет обеими картами. Короткий повтор останется на последнем кадре.</small>
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { Attempt } from '../lib/turnChecks/history';
import TurnPlayback from './TurnPlayback.vue';
const props = defineProps<{ attempts: Attempt[]; shape: [number, number]; zoom: boolean; initial?: string }>();
const emit = defineEmits<{ clear: []; repeat: [title: string] }>();
const [width, height] = props.shape;
const confirm = ref(false),
  step = ref(0);
const titles = computed(() => [...new Set(props.attempts.flatMap((a) => a.records.map((r) => r.title)))]);
const title = ref(titles.value.includes(props.initial ?? '') ? props.initial! : titles.value[0]);
const choices = computed(() =>
  props.attempts.flatMap((a) => a.records.filter((r) => r.title === title.value).map((r) => ({ r, at: a.at })))
);
const chosen = ref<number[]>([]);
const bounds = computed(() => {
  if (!props.zoom || width !== height) return '0 0 ' + width + ' ' + height;
  const points = chosen.value.flatMap(
    (i) => choices.value[i]?.r.frames.flatMap((f) => [...f.start, ...f.end]) ?? []
  );
  // Both attempts use the same scale, including the base and the scenario's goal.
  const size = Math.min(width, Math.max(14, ...points.map((n) => n + 2)));
  return '0 0 ' + size + ' ' + size;
});
watch(
  choices,
  (v) => {
    chosen.value = v.length > 1 ? [1, 0] : [0];
    confirm.value = false;
  },
  { immediate: true }
);
watch(
  chosen,
  () => {
    step.value = 0;
  },
  { deep: true }
);
const length = computed(() => Math.max(...chosen.value.map((i) => choices.value[i]?.r.frames.length ?? 0)));
const stamp = (at: number) =>
  new Date(at).toLocaleString('ru-RU', {
    day: 'numeric',
    month: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
function frame(i: number) {
  const f = choices.value[i].r.frames;
  return f[Math.min(f.length - 1, step.value)];
}
function trail(i: number) {
  const f = choices.value[i].r.frames;
  return [f[0].start, ...f.slice(0, step.value + 1).map((t) => t.end)]
    .map(([x, y]) => x + 0.5 + ',' + (y + 0.5))
    .join(' ');
}
</script>
<style scoped>
.history {
  font-size: 0.87rem;
}
.tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.6rem;
}
.pair {
  display: flex;
  gap: 0.8rem;
  margin-top: 0.7rem;
}
.pair > div {
  flex: 1;
  min-width: 0;
}
svg {
  display: block;
  width: 100%;
  margin: 0.5rem auto;
  background: #edf5fc;
  border-radius: 0.45rem;
  max-height: 42vh;
}
text {
  font-size: 0.8px;
  font-family: monospace;
  font-weight: 600;
}
.caption {
  margin-top: 0.4rem;
}
@media (max-width: 600px) {
  .pair {
    flex-direction: column;
  }
  .pair svg {
    max-height: 28vh;
  }
}
</style>
