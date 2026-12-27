<template>
  <section class="agp-card p-3 preview" aria-label="Программа участника">
    <div class="preview-head">
      <h2 class="h5 mb-0">{{ player.name }} · {{ role }}</h2>
      <button class="btn btn-sm btn-outline-secondary" aria-label="Вернуться к матчам" @click="emit('close')">
        <AppIcon name="back" /> К матчам
      </button>
    </div>
    <small v-if="error" class="text-danger" role="alert">{{ error }}</small>
    <small v-else-if="!source">Загружаем код…</small>
    <template v-else-if="version">
      <div class="preview-head">
        <div class="btn-group btn-group-sm" role="group" aria-label="Версия программы">
          <button
            v-for="part of parts"
            :key="part"
            class="btn"
            :class="part === selected ? 'btn-primary' : 'btn-outline-primary'"
            :aria-pressed="selected === part"
            @click="selected = part"
          >
            {{ part === 'published' ? 'Опубликовано' : 'Черновик' }} · v{{ source[part]?.revision }}
          </button>
        </div>
        <small class="text-muted">Только просмотр</small>
      </div>
      <CodeEditor :key="selected" :model-value="version.code" readonly />
    </template>
    <small v-else class="text-muted">У этого персонажа пока нет сохранённой программы.</small>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { Player } from '../lib/teamLobby';
import { request } from '../lib/api';
import AppIcon from './AppIcon.vue';
import CodeEditor from './CodeEditor.vue';

type Part = 'published' | 'draft';
type Source = Record<Part, { code: string; revision: number } | null> & {
  author: string | null;
  character: string;
};
const props = defineProps<{ path: string; team: string; player: Player; role: string }>();
const emit = defineEmits<{ close: [] }>();
const source = ref<Source>(),
  error = ref(''),
  selected = ref<Part>('published');
const parts = computed(() => (['published', 'draft'] as const).filter((key) => source.value?.[key]));
const version = computed(() => source.value?.[selected.value]);

// Refresh only when the selected author's versions change, never on every lobby poll.
watch(
  () =>
    [
      props.path,
      props.team,
      props.player.slot,
      props.player.uid,
      props.player.character,
      props.player.published,
      props.player.revision,
    ].join('/'),
  async (_, old, onCleanup) => {
    const controller = new AbortController();
    onCleanup(() => controller.abort());
    error.value = '';
    const player = props.player;
    const previous = source.value;
    if (!old || previous?.author !== (player.uid ?? null) || previous?.character !== player.character)
      source.value = undefined;
    try {
      const next = await request<Source>(
        props.path + '/teams/' + encodeURIComponent(props.team) + '/code/' + encodeURIComponent(player.slot),
        { signal: controller.signal },
      );
      if (controller.signal.aborted) return;
      if (next.author !== (player.uid ?? null) || next.character !== player.character)
        throw new Error('Состав изменился. Откройте код ещё раз.');
      if (!source.value || !next[selected.value]) selected.value = next.published ? 'published' : 'draft';
      source.value = next;
    } catch (e) {
      if (!controller.signal.aborted)
        error.value = e instanceof Error ? e.message : 'Не удалось загрузить код';
    }
  },
  { immediate: true },
);
</script>
<style scoped>
.preview {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.preview-head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  overflow-wrap: anywhere;
}
.preview :deep(.cm-editor) {
  height: clamp(270px, 49vh, 720px);
}
</style>
