<template>
  <section class="agp-game-reference" aria-label="Условие и API игры">
    <header>
      <strong>Условие и справка</strong>
      <button type="button" class="agp-panel-toggle" @click="$emit('close')">Вернуться к полю</button>
    </header>
    <div class="agp-insight-tabs" role="tablist" aria-label="Справка по игре">
      <button v-for="tab in tabs" :key="tab.id" type="button" role="tab" :aria-selected="active === tab.id"
        :class="{ active: active === tab.id }" @click="active = tab.id">{{ tab.label }}</button>
    </div>
    <div :key="active" class="agp-reference-content">
      <template v-if="active === 'task'">
        <h2>{{ title }}</h2>
        <p>{{ description }}</p>
        <MarkdownContent v-if="instruction" class="agp-reference-callout" :source="instruction" />
        <pre v-if="signature">{{ signature }}</pre>
        <p v-if="moveExample">{{ moveExample }}</p>
      </template>
      <template v-else-if="active === 'api'">
        <pre v-if="signature">{{ signature }}</pre>
        <MarkdownContent v-for="link in docs?.links.filter(l => l.content)" :key="link.path"
          navigation="panel" :game-slug="docs?.slug" :source="link.content!" />
        <p v-if="!docs?.links.some(l => l.content)">{{ instruction || 'Дополнительная справка пока не добавлена.' }}</p>
      </template>
      <template v-else-if="argumentsPreview">
        <p>{{ isActual ? 'Данные на выбранном ходу' : 'Пример до запуска' }} · большие массивы сокращены</p>
        <pre class="input-example">{{ formatExample(argumentsPreview) }}</pre>
      </template>
      <template v-else>
        <p>{{ isActual ? 'Для этого хода входные данные не записаны.' : 'Данные появятся после первого хода.' }}</p>
        <button class="agp-panel-toggle" type="button" @click="active = 'api'">Открыть API</button>
      </template>
    </div>
  </section>
</template>
<script setup lang="ts">
import { gameProfile } from '../lib/gameProfile';
import { computed, ref, watch } from 'vue';
import MarkdownContent from './MarkdownContent.vue';
import { entrySignature, formatExample, inputExample, moveExampleFor } from '../lib/gameReference';
import type { ReplayRecord } from '../lib/replayInsights';
import type { GameDocumentationDto } from '../lib/api';
const props = defineProps<{
  title: string; description?: string | null; instruction?: string | null; template: string;
  docs: GameDocumentationDto | null; frame: ReplayRecord; arguments?: unknown; isActual: boolean; slotKey?: string;
}>();
defineEmits<{ (e: 'close'): void }>();
const tabs = [{ id: 'task', label: 'Задание' }, { id: 'api', label: 'API' }, { id: 'input', label: 'Входные данные' }];
const active = ref('task');
const storageKey = computed(() => props.docs?.slug && 'arena.reference.' + props.docs.slug);
watch(storageKey, key => {
  if (!key) return;
  let previous: string | null = null;
  try { previous = sessionStorage.getItem(key); } catch { /* Storage is optional. */ }
  active.value = tabs.find(tab => tab.id === previous)?.id ?? 'task';
}, { immediate: true });
watch(active, tab => {
  try { if (storageKey.value) sessionStorage.setItem(storageKey.value, tab); } catch { /* Private mode. */ }
});
const signature = computed(() => entrySignature(props.template, props.instruction ?? ''));
const config = computed(() => gameProfile(props.docs?.slug).reference);
const argumentsPreview = computed(() => props.arguments ?? inputExample(signature.value, props.frame, props.slotKey, config.value));
const moveExample = computed(() => moveExampleFor(props.frame, config.value));
</script>
<style scoped>
.agp-reference-content pre.input-example { max-height: none; white-space: pre; overflow-x: auto; }
</style>
