<template>
  <div class="playback" role="group" aria-label="Воспроизведение">
    <button aria-label="К началу" title="К началу" :disabled="!step && !playing" @click="seek(0)"><AppIcon name="refresh" /></button>
    <button aria-label="Предыдущий ход" :disabled="!step" @click="seek(step - 1)"><AppIcon name="previous" /></button>
    <button class="toggle" :aria-label="playing ? 'Пауза' : 'Воспроизвести'" :disabled="count < 2" @click="toggle">
      <AppIcon :name="playing ? 'pause' : 'play'" />
    </button>
    <button aria-label="Следующий ход" :disabled="step === count - 1" @click="seek(step + 1)"><AppIcon name="next" /></button>
    <strong>Ход {{ step + 1 }} из {{ count }}</strong>
    <select v-model.number="speed" aria-label="Скорость повтора">
      <option v-for="value in [0.5, 1, 2, 4]" :key="value" :value="value">{{ value }}×</option>
    </select>
    <input type="range" min="1" :max="count" :value="step + 1" aria-label="Номер хода"
      @input="seek(Number(($event.target as HTMLInputElement).value) - 1)" />
  </div>
</template>

<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue';
import AppIcon from './AppIcon.vue';

const props = defineProps<{ count: number; step: number }>();
const emit = defineEmits<{ change: [number] }>();
const playing = ref(false);
const speed = ref(1);
let timer: number | undefined;
function pause() {
  window.clearInterval(timer);
  playing.value = false;
}
function seek(step: number) {
  pause();
  emit('change', step);
}
function toggle() {
  if (playing.value) return pause();
  if (props.step === props.count - 1) emit('change', 0);
  playing.value = true;
  timer = window.setInterval(() => {
    const next = props.step + 1;
    if (next < props.count) emit('change', next);
    if (next >= props.count - 1) pause();
  }, 850 / speed.value);
}
defineExpose({ pause });
watch(speed, () => {
  if (playing.value) {
    pause();
    toggle();
  }
});
onUnmounted(pause);
</script>

<style scoped>
.playback { display: flex; flex-wrap: wrap; align-items: center; gap: .28rem; font-size: .85rem; padding: .5rem 0; }
button, select { border: 0; border-radius: .5rem; background: var(--agp-surface-soft); color: var(--agp-text); height: 2rem; }
button { width: 2rem; display: grid; place-items: center; }
button:disabled { opacity: .4; }
button:not(:disabled):hover { background: var(--agp-primary-soft); color: var(--agp-primary); }
.toggle { background: var(--agp-primary); color: var(--arena-on-primary); }
button svg { width: 1.15rem; height: 1.15rem; }
strong { margin: 0 auto; font-variant-numeric: tabular-nums; }
input { flex-basis: 100%; width: 100%; cursor: pointer; accent-color: var(--agp-primary); }
@media (max-width: 380px) { .playback { gap: .12rem; font-size: .78rem; } button { width: 1.68rem; } }
</style>
