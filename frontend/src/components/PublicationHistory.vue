<template>
  <div class="versions">
    <div class="btn-group btn-group-sm" role="group" aria-label="Версия программы">
      <button type="button" class="btn" :class="!open ? 'btn-primary' : 'btn-outline-primary'"
        :aria-pressed="!open" @click="open = false">Черновик</button>
      <button type="button" class="btn" :class="open ? 'btn-primary' : 'btn-outline-primary'"
        :aria-pressed="open" @click="open = true">
        <AppIcon name="history" /> {{ published ? 'Опубликовано · v' + published : 'История публикаций' }}
      </button>
    </div>
    <template v-if="open && history?.versions.length">
      <label class="picker">
        История
        <select class="form-select form-select-sm" aria-label="История публикаций" :value="history.selected_id"
          :disabled="busy || loading" @change="load(Number(($event.target as HTMLSelectElement).value))">
          <option v-for="item in history.versions" :key="item.id" :value="item.id">
            {{ label(item) }}
          </option>
        </select>
      </label>
      <template v-if="!locked && selected && !loading && !error">
        <small v-if="same" class="text-muted">Совпадает с черновиком</small>
        <button v-else type="button" class="btn btn-sm btn-outline-primary restore"
          :disabled="busy || unsaved" @click="confirming = true">Восстановить в черновик</button>
      </template>
    </template>
  </div>
  <template v-if="open">
    <p v-if="loading" role="status">Загружаем публикации…</p>
    <div v-else-if="error" role="alert" class="text-danger">
      {{ error }} <button class="btn btn-sm btn-outline-primary" @click="load()">Повторить</button>
    </div>
    <CodeEditor v-else-if="history?.code != null" :key="history.selected_id ?? 0"
      :model-value="history.code" readonly />
    <p v-else class="text-muted">Для этой роли пока нет публикаций.</p>
    <LobbyDialog v-if="confirming && selected && !locked" title="Заменить черновик?" :busy="busy" @close="confirming = false">
      <p>Текущий черновик для роли «{{ role }}»{{ seat ? ' на месте ' + seat : '' }} будет заменён кодом версии
        <strong>v{{ selected.revision }}</strong>. Изменения в черновике будут потеряны.</p>
      <p>Публикации и код для матчей останутся прежними.</p>
      <div class="d-flex flex-wrap gap-2 justify-content-end">
        <button type="button" class="btn btn-outline-secondary" :disabled="busy" @click="confirming = false">Отмена</button>
        <button type="button" class="btn btn-primary" :disabled="busy || unsaved" @click="confirm">Заменить черновик</button>
      </div>
    </LobbyDialog>
  </template>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue';
import { request } from '../lib/api';
import AppIcon from './AppIcon.vue';
import CodeEditor from './CodeEditor.vue';
import LobbyDialog from './LobbyDialog.vue';

type Version = { id: number; revision: number; origin: string; recorded_at: string | null };
type History = { versions: Version[]; selected_id: number | null; current_id: number | null; code: string | null };
const props = defineProps<{
  path: string; role: string; seat?: number; published?: number; revision?: number;
  locked: boolean; busy: boolean; unsaved: boolean; draft: string; draftPublished: boolean;
}>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ restore: [id: number, version: number] }>();
const history = ref<History>();
const selected = computed(() => history.value?.versions.find(v => v.id === history.value?.selected_id));
const same = computed(() => !props.unsaved && (history.value?.code === props.draft ||
  (props.draftPublished && selected.value?.id === history.value?.current_id)));
const confirming = ref(false);
const error = ref('');
const loading = ref(false);
let controller: AbortController | undefined;
const date = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'medium' });
function label(v: Version) {
  const when = v.recorded_at ? date.format(new Date(v.recorded_at)) : 'до обновления';
  return 'v' + v.revision + (v.id === history.value?.current_id ? ' · текущая' : '') +
    ' · ' + (v.origin === 'match' ? 'в матче ' : '') + when;
}
async function load(id?: number) {
  controller?.abort();
  controller = new AbortController();
  const { signal } = controller;
  error.value = '';
  loading.value = true;
  try {
    const result = await request<History>(props.path + (id == null ? '' : '?publication_id=' + id), { signal });
    if (!signal.aborted) history.value = result;
  } catch {
    if (!signal.aborted) error.value = 'Не удалось загрузить публикацию.';
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}
watch([open, () => props.path, () => props.published], () => {
  controller?.abort();
  history.value = undefined;
  confirming.value = false;
  if (open.value) void load();
}, { immediate: true });
watch([() => props.locked, () => props.revision], () => { confirming.value = false; });
onUnmounted(() => controller?.abort());
function confirm() {
  if (!confirming.value || !selected.value || props.locked || props.unsaved || props.busy) return;
  confirming.value = false;
  emit('restore', selected.value.id, selected.value.revision);
}
</script>

<style scoped>
.versions, .picker { display: flex; align-items: center; gap: .5rem; min-width: 0; }
.versions { flex-wrap: wrap; }
.versions .btn { display: inline-flex; gap: .35rem; align-items: center; justify-content: center; }
.picker { font-size: .85rem; color: var(--agp-text-muted); }
.picker select { width: auto; min-width: 0; }
.restore { margin-left: auto; }
@container team-room (max-width: 660px) {
  .versions > * { width: 100%; }
  .picker select { flex: 1; }
  .versions .btn, .picker select { min-height: 38px; }
}
</style>
