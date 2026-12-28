<template>
  <div class="show-field" :class="{ preloading: view.show.phase === 'countdown' }">
    <iframe
      v-if="url && !failed"
      ref="renderer"
      :src="url"
      :title="game.title"
      sandbox="allow-scripts"
      @load="initialize"
      @error="failed = true"
    ></iframe>
    <div v-if="!url || failed || !frame" class="show-field-message">
      <h2>{{ view.match.team_ids.map(view.name).join(' · ') }}</h2>
      <p>{{ failed ? 'Не удалось загрузить игровое поле' : 'Идёт матч' }}</p>
      <p v-if="view.show.frame_count > 1">Кадр {{ index + 1 }} из {{ view.show.frame_count }}</p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import type { ShowUpdate } from '../../lib/api';
import type { ShowView } from '../../lib/competitionShow';
import { rendererInit, rendererState, rendererUrl } from '../../lib/rendererProtocol';
import { sanitizeForPostMessage } from '../../lib/postMessage';
import { replayHold } from '../../lib/replayTiming';
const props = defineProps<{
  view: ShowView;
  game: NonNullable<ShowUpdate['game']>;
  frame?: ShowUpdate['frame'];
  index: number;
}>();
const emit = defineEmits<{ sound: [cue: unknown] }>();
const url = computed(() => rendererUrl(props.game.renderer_url));
const renderer = ref<HTMLIFrameElement>();
const failed = ref(false);
let initialized = false;
let lastIndex = -1;
function send(message: unknown) {
  renderer.value?.contentWindow?.postMessage(sanitizeForPostMessage(message), '*');
}
function initialize() {
  if (!initialized) {
    initialized = true;
    send(
      rendererInit(
        props.view.competition.game_id,
        props.game.slug,
        'competition_match',
        props.view.match.match_id,
        props.game.player_names,
      ),
    );
    send({ type: 'agp.renderer.layout', payload: { controls: 'external' } });
  }
  draw();
}
function draw() {
  if (!initialized || !props.frame || props.index === lastIndex) return;
  const { tick, phase, frame } = props.frame;
  const motion =
    lastIndex === props.index - 1 && lastIndex >= 0 && !props.view.show.paused_at
      ? (props.view.show.frame_ms + replayHold(frame)) / props.view.show.speed
      : 0;
  send(rendererState(tick, phase, frame, motion));
  lastIndex = props.index;
}
function onMessage(event: MessageEvent) {
  if (!renderer.value || event.source !== renderer.value.contentWindow) return;
  if (event.data?.type === 'agp.renderer.sound' && props.frame && !props.view.show.paused_at &&
      event.data.payload?.tick === props.frame.tick) emit('sound', event.data.payload.cue);
  if (event.data?.type === 'agp.renderer.ready') initialize();
  if (event.data?.type === 'agp.renderer.error') failed.value = true;
}
watch(() => props.frame, draw, { flush: 'post' });
onMounted(() => window.addEventListener('message', onMessage));
onUnmounted(() => window.removeEventListener('message', onMessage));
</script>
