<template>
  <div class="agp-replay-player" role="group" aria-label="Управление повтором">
    <span v-if="live" class="agp-replay-live small text-muted">{{ liveLabel }}</span>
    <div v-else class="agp-replay-transport">
      <button type="button" class="agp-icon-button agp-icon-button--replay" :disabled="!canPlay" :title="playing ? 'Пауза (Space)' : 'Воспроизвести повтор (Space)'" :aria-label="playing ? 'Пауза повтора' : 'Воспроизвести повтор'" @click="$emit('toggle')">
        <AppIcon :name="playing ? 'pause' : 'play'" />
      </button>
      <button type="button" class="agp-icon-button agp-icon-button--ghost" :disabled="!canStepBackward" title="Предыдущий кадр (←)" aria-label="Предыдущий кадр" @click="$emit('step', -1)"><AppIcon name="previous" /></button>
      <button type="button" class="agp-icon-button agp-icon-button--ghost" :disabled="!canStepForward" title="Следующий кадр (→)" aria-label="Следующий кадр" @click="$emit('step', 1)"><AppIcon name="next" /></button>
    </div>
    <span class="agp-replay-position mono">{{ frameCount ? (describeFrame ? frameLabel : `${frameIndex + 1} / ${frameCount}`) : 'Нет повтора' }}</span>
    <div ref="track" class="agp-replay-track">
      <input class="form-range agp-player-range" type="range" min="0" :max="Math.max(0, frameCount - 1)" :value="frameIndex" :disabled="seekDisabled || frameCount < 2" aria-label="Кадр повтора" :aria-valuetext="frameLabel" @input="$emit('update:frameIndex', Number(($event.target as HTMLInputElement).value))" />
      <div v-if="markers.length && frameCount > 1 && !seekDisabled" class="agp-replay-markers" aria-label="События на шкале">
        <button v-for="marker in visibleMarkers" :key="marker.id" type="button"
          :class="`agp-replay-marker agp-replay-marker--${marker.tone}`"
          :style="{ left: `${marker.frame * 100 / (frameCount - 1)}%` }"
          :title="markerText(marker)" :aria-label="markerText(marker)" @click="seek(marker)" />
      </div>
    </div>
    <label v-if="!live" class="agp-speed-control">
      <span class="visually-hidden">Скорость повтора</span>
      <select class="form-select agp-speed-select" :value="delay" @change="$emit('update:delay', Number(($event.target as HTMLSelectElement).value))">
        <option v-if="!REPLAY_SPEEDS.some(speed => speed.delay === delay)" :value="delay">{{ (1000 / delay).toLocaleString('ru', { maximumFractionDigits: 2 }) }}×</option>
        <option v-for="speed in REPLAY_SPEEDS" :key="speed.delay" :value="speed.delay">{{ speed.label }}</option>
      </select>
    </label>
    <div v-if="$slots.default" class="agp-player-side-buttons"><slot /></div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import AppIcon from './AppIcon.vue';
import { REPLAY_SPEEDS } from '../lib/replayPlayback';
import { spacedReplayMoments, type ReplayMoment } from '../lib/replayInsights';

const props = withDefaults(defineProps<{
  frameIndex: number;
  frameCount: number;
  playing: boolean;
  delay: number;
  canPlay: boolean;
  canStepBackward: boolean;
  canStepForward: boolean;
  seekDisabled?: boolean;
  live?: boolean;
  liveLabel?: string;
  describeFrame?: boolean;
  markers?: ReplayMoment[];
  actorNames?: Record<string, string>;
}>(), { seekDisabled: false, live: false, liveLabel: 'Первый показ', markers: () => [] });

const frameLabel = computed(() => props.frameCount ? `Кадр ${props.frameIndex + 1} из ${props.frameCount}` : 'Повтор недоступен');
const track = ref<HTMLElement>();
const width = ref(0);
const resize = new ResizeObserver(([entry]) => { width.value = entry.contentRect.width - 16; });
onMounted(() => { if (track.value) resize.observe(track.value); });
onUnmounted(() => resize.disconnect());
const visibleMarkers = computed(() => spacedReplayMoments(props.markers, props.frameCount, width.value));
function markerText(marker: ReplayMoment) {
  const actor = marker.role && props.actorNames?.[marker.role];
  return `Ход ${marker.tick} · ${marker.label}` + (actor ? ' · ' + actor : '');
}
function seek(marker: ReplayMoment) {
  if (props.seekDisabled) return;
  if (props.playing) emit('toggle');
  emit('update:frameIndex', marker.frame);
}

const emit = defineEmits<{
  (event: 'update:frameIndex', value: number): void;
  (event: 'update:delay', value: number): void;
  (event: 'toggle'): void;
  (event: 'step', direction: -1 | 1): void;
}>();
</script>
