<template>
  <div ref="panel" class="trial">
    <button v-if="running" type="button" class="btn btn-sm btn-outline-danger" @click="stop">
      Остановить проверку
    </button>
    <template v-else-if="!after">
      <button type="button" class="btn btn-sm btn-primary" @click="run">Проверить исправление</button>
      <small>На копии кода, без изменений в редакторе.</small>
    </template>
    <p v-if="error" role="alert" class="text-danger">{{ error }}</p>
    <div v-if="after" role="status">
      <strong>{{ title }}</strong>
      <p><b>Было</b> · {{ trial.before }}</p>
      <p><b>С правкой</b> · {{ after.selected }}</p>
      <template v-if="after.comparison">
        <p><b>Пройдено сценариев</b> · {{ after.comparison.before }} → {{ after.comparison.after }} из {{ after.comparison.total }}</p>
        <p v-if="after.comparison.gained.length" class="text-success">Теперь пройдены · {{ after.comparison.gained.join(', ') }}</p>
        <p v-if="after.comparison.lost.length" class="text-danger">Перестали проходить · {{ after.comparison.lost.join(', ') }}</p>
      </template>
      <p v-else-if="trial.baseline">Не удалось сравнить все сценарии.</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, shallowRef } from 'vue';
import { testFix, type CheckReply, type Trial, type TrialResult } from '../lib/turnChecks/checkFix';

const props = defineProps<{
  game: string; character: string; code: string; reply: CheckReply; trial: Trial; title: string;
}>();
const running = shallowRef<AbortController>();
const panel = ref<HTMLElement>();
const error = ref('');
const after = ref<TrialResult>();
function stop() {
  running.value?.abort();
  running.value = undefined;
}
onBeforeUnmount(stop);

async function run() {
  if (running.value) return;
  const task = new AbortController();
  running.value = task;
  error.value = '';
  try {
    const { runChecks } = await import('../lib/turnChecks/runChecks');
    task.signal.throwIfAborted();
    const result = await testFix(runChecks, props.game, props.character, props.code, props.reply, props.trial, task.signal);
    if (!task.signal.aborted) after.value = result;
  } catch (e) {
    if (!task.signal.aborted) error.value = e instanceof Error ? e.message : 'Проверка недоступна.';
  } finally {
    if (running.value === task) {
      running.value = undefined;
      await nextTick();
      panel.value?.scrollIntoView({ block: 'nearest' });
    }
  }
}
</script>

<style scoped>
.trial { border-top: 1px solid var(--agp-border); margin-top: .65rem; padding-top: .6rem; scroll-margin-bottom: 1.5rem; font-size: .84rem; }
.trial p { margin: .25rem 0 0; }
.trial button { max-width: 100%; }
.trial small { margin-top: .35rem; }
</style>
