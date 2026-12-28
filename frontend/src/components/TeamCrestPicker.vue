<template>
  <button
    v-if="!dialogOnly"
    type="button"
    class="btn btn-outline-secondary crest-trigger"
    :class="{ 'btn-sm': !preview }"
    aria-haspopup="dialog"
    :disabled="disabled"
    @click="open"
  >
    <TeamCrest v-if="preview" :symbol="value" aria-hidden="true" />
    {{ preview ? (value ? 'Герб' : 'Номерной щит') : 'Изменить герб' }}
  </button>
  <Teleport to="body">
    <dialog ref="dialog" class="crest-dialog" aria-label="Герб команды" @click.self="dialog?.close()" @close="emit('close')">
      <form class="p-3" @submit.prevent="choose">
        <h2 class="h5 mb-1">Герб команды</h2>
        <p class="small text-muted mb-3">
          <template v-if="owners.size < crests.length">Под занятыми гербами указаны команды.</template>
          <template v-else-if="ownId">Все гербы заняты. Пока у вашей команды остаётся номерной щит.</template>
          <template v-else>Все гербы заняты. Для новой команды Арена выдаст щит с номером.</template>
        </p>
        <div class="crest-options">
          <fieldset class="crest-grid" :disabled="disabled">
            <legend class="visually-hidden">Выберите символ</legend>
            <label v-for="crest in crests" :key="crest.id" :class="{ reserved: owners.has(crest.id) }"
              :title="crestLabel(crest)" :tabindex="owners.has(crest.id) ? 0 : undefined"
              :aria-label="owners.has(crest.id) ? crestLabel(crest) : undefined">
              <input v-model="selected" type="radio" name="crest" :value="crest.id"
                :aria-label="crestLabel(crest)" :disabled="owners.has(crest.id)" class="visually-hidden" />
              <TeamCrest :symbol="crest.id" aria-hidden="true" />
              <span v-if="owners.has(crest.id)" class="reserved-label">
                <span class="taken">Занят · </span>{{ owners.get(crest.id) }}
              </span>
              <span v-else>{{ crest.label }}</span>
            </label>
          </fieldset>
        </div>
        <p v-if="selected && owners.has(selected)" role="status" class="small mt-2 mb-0">
          Герб уже у команды «{{ owners.get(selected) }}». Выберите другой.
        </p>
        <div class="d-flex justify-content-end gap-2 mt-3">
          <button type="button" class="btn btn-outline-secondary" @click="dialog?.close()">Отмена</button>
          <button type="submit" class="btn btn-primary" :disabled="disabled || !selected || owners.has(selected)">Выбрать</button>
        </div>
      </form>
    </dialog>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue';
import type { Team } from '../lib/teamLobby';
import TeamCrest from './TeamCrest.vue';
import { crests, crestById, crestOwners, type CrestId } from '../lib/teamCrests';

const props = defineProps<{
  value?: string | null;
  teams: Team[];
  ownId?: string;
  disabled?: boolean;
  preview?: boolean;
  dialogOnly?: boolean;
}>();
const owners = computed(() => crestOwners(props.teams, props.ownId));
function crestLabel(crest: typeof crests[number]) {
  const owner = owners.value.get(crest.id);
  return owner ? crest.label + ' · Занят командой «' + owner + '»' : crest.label;
}
const emit = defineEmits<{ select: [symbol: CrestId]; close: [] }>();
const dialog = ref<HTMLDialogElement>();
const selected = ref<CrestId>();

onMounted(() => { if (props.dialogOnly) void open(); });

async function open() {
  const current = crestById(props.value)?.id;
  selected.value = current && !owners.value.has(current) ? current : undefined;
  await nextTick();
  dialog.value?.showModal();
  dialog.value?.querySelector<HTMLInputElement>('input:checked')?.focus();
}
function choose() {
  if (props.disabled || !selected.value || owners.value.has(selected.value)) return;
  if (selected.value !== props.value) emit('select', selected.value);
  dialog.value?.close();
}
</script>

<style scoped>
.crest-trigger { display: inline-flex; gap: .45rem; align-items: center; }
.crest-trigger .team-crest { width: 1.5rem; }
.crest-dialog {
  width: min(94vw, 36rem);
  max-height: 92dvh;
  border: 1px solid var(--agp-border);
  border-radius: 1rem;
  background: var(--agp-surface);
  color: var(--agp-text);
  padding: 0;
}
.crest-dialog::backdrop { background: #04132bad; }
.crest-dialog form {
  display: flex;
  flex-direction: column;
  max-height: calc(92dvh - 2px);
}
.crest-options {
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.crest-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: .35rem;
}
.crest-grid label {
  position: relative;
  display: grid;
  justify-items: center;
  align-content: start;
  gap: .35rem;
  text-align: center;
  font-size: .78rem;
  line-height: 1.1;
  cursor: pointer;
  padding: .5rem .15rem;
  border-radius: .6rem;
  border: 2px solid transparent;
}
.crest-grid .team-crest { width: 3rem; }
.crest-grid label, .crest-grid label > span { min-width: 0; overflow-wrap: anywhere; }
.crest-grid .reserved { cursor: not-allowed; color: var(--agp-text-muted); }
.reserved .team-crest { opacity: .43; filter: grayscale(.85); }
.reserved-label { max-width: 100%; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
.crest-grid label:not(.reserved):hover { background: var(--agp-surface-soft); }
.crest-grid label:has(:checked) {
  border-color: var(--agp-primary);
  background: color-mix(in srgb, var(--agp-primary) 10%, transparent);
}
.taken { display: none; }
.reserved:is(:focus, :hover) .taken { display: inline; }
.crest-grid .reserved:focus-visible, .crest-grid label:has(:focus-visible) { outline: 2px solid var(--agp-text); outline-offset: -2px; }
@media (max-width: 510px) {
  .crest-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .1rem; }
  .crest-grid label { font-size: .68rem; }
  .crest-grid .team-crest { width: 2.45rem; }
}
@media (max-width: 355px) {
  .crest-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .crest-grid label { padding-block: .15rem; }
}
</style>
