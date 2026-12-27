<template>
  <button
    v-if="available"
    type="button"
    :aria-label="label"
    :title="label"
    :aria-pressed="active"
    @click.stop="toggle"
  >
    <AppIcon :name="active ? 'sound' : 'muted'" />
  </button>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { playSound, saveSound, soundEnabled, startBlizzard } from '../lib/gameSounds';
import AppIcon from './AppIcon.vue';

const props = defineProps<{ blizzard: boolean }>();
const available = ref(typeof AudioContext !== 'undefined');
const active = ref(false);
const label = computed(() => active.value ? 'Выключить звук' : 'Включить звук');
let context: AudioContext | undefined;
let enabled = soundEnabled();

// Follow the weather, not individual ticks. Resuming in a storm starts one loop.
watch(() => active.value && props.blizzard, (playing, _, onCleanup) => {
  if (playing && context) onCleanup(startBlizzard(context));
}, { flush: 'sync' });

function stop() {
  active.value = false;
  if (context) {
    context.onstatechange = null;
    void context.close().catch(() => {});
    context = undefined;
  }
}

function enable() {
  if (!available.value || !enabled || active.value || document.hidden) return;
  try {
    const audio = context ??= new AudioContext();
    const sync = () => { active.value = audio.state === 'running'; };
    audio.onstatechange = sync;
    sync();
    if (!active.value) void audio.resume().catch(() => {});
  } catch {
    available.value = false;
  }
}

function toggle() {
  enabled = !active.value;
  saveSound(enabled);
  if (enabled) enable();
  else stop();
}

function play(cue: unknown) {
  if (enabled && context && !document.hidden) playSound(context, cue);
}

function visibilityChanged() {
  if (document.hidden) stop();
  else enable();
}

// Some browsers require a fresh gesture even with a saved preference.
onMounted(() => {
  enable();
  document.addEventListener('visibilitychange', visibilityChanged);
  window.addEventListener('click', enable);
  window.addEventListener('keydown', enable);
});
onUnmounted(() => {
  document.removeEventListener('visibilitychange', visibilityChanged);
  window.removeEventListener('click', enable);
  window.removeEventListener('keydown', enable);
  stop();
});
defineExpose({ play });
</script>
