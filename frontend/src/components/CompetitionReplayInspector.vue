<template>
  <section class="replay-inspector" aria-labelledby="inspector-heading">
    <header>
      <h2 class="h6 mb-0" id="inspector-heading">Инспектор повтора</h2>
      <button class="btn btn-sm btn-outline-secondary" type="button" @click="emit('close')">Закрыть</button>
    </header>
    <div class="summary">
      <strong>{{ name }}</strong>
      <span>{{ status }}</span>
      <strong>Счёт {{ matchScoreLabel(score) }}</strong>
      <RunReasonBadge v-if="run.error_message" :reason="run.error_message" />
    </div>
    <p v-if="loading" role="status">Загрузка повтора…</p>
    <p v-else-if="error" class="text-danger" role="alert">{{ error }}</p>
    <p v-else-if="replay" class="small text-muted">
      Кадры · {{ replay.frames.length }}　События · {{ replay.events.length }}　Обновлено {{ updated }}
    </p>
    <details class="small">
      <summary>Технические детали и JSON</summary>
      <div v-for="field in fields" :key="field.label" class="field">
        <header>
          <strong>{{ field.label }}</strong>
          <button class="btn btn-sm btn-outline-secondary" type="button"
            :aria-label="'Копировать ' + field.label" @click="copy(field)">
            {{ copied === field.label ? 'Скопировано' : 'Копировать' }}
          </button>
        </header>
        <pre class="mono">{{ field.value }}</pre>
      </div>
      <span role="status">{{ copyError }}</span>
    </details>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { getRunReplay, type ReplayDto, type CompetitionRunItemDto } from '../lib/api';
import { matchScoreLabel } from '../lib/matchOutcome';
import RunReasonBadge from './RunReasonBadge.vue';

const props = defineProps<{ run: CompetitionRunItemDto; name: string; status: string; score: number | null }>();
const emit = defineEmits<{ close: [] }>();
const replay = ref<ReplayDto | null>(null);
const loading = ref(true);
const error = ref('');
const copied = ref('');
const copyError = ref('');
const updated = computed(() => replay.value ? new Date(replay.value.updated_at).toLocaleString('ru-RU') : '');
const fields = computed(() => {
  const values = [
    { label: 'ID запуска', value: props.run.run_id },
    { label: 'ID участника', value: props.run.team_id },
  ];
  if (replay.value) values.push(
    { label: 'ID повтора', value: replay.value.replay_id },
    { label: 'JSON сводки', value: JSON.stringify(replay.value.summary, null, 2) },
  );
  return values;
});
async function copy(field: { label: string; value: string }) {
  copied.value = copyError.value = '';
  try {
    await navigator.clipboard.writeText(field.value);
    copied.value = field.label;
  } catch {
    copyError.value = 'Выделите значение и скопируйте вручную.';
  }
}
onMounted(async () => {
  try {
    replay.value = await getRunReplay(props.run.run_id);
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Повтор недоступен';
  } finally { loading.value = false; }
});
</script>

<style scoped>
.replay-inspector { display: grid; gap: .6rem; overflow-wrap: anywhere; scroll-margin-block: 5rem; }
header, .summary { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem 1rem; }
header { justify-content: space-between; }
p { margin: 0; }
details { border: 1px solid var(--agp-border); border-radius: 8px; padding: .8rem; }
summary { cursor: pointer; }
.field { margin-top: .6rem; }
pre { margin: .25rem 0 0; padding: .5rem; max-height: 18rem; white-space: pre-wrap; overflow: auto; user-select: all; background: var(--agp-surface-soft); }
</style>
