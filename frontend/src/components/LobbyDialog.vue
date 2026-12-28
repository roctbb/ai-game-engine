<template>
  <Teleport to="body">
    <div class="lobby-backdrop" @click.self="close">
      <section v-dialog-focus="close" class="lobby-dialog" :class="{ wide, pinned: !!$slots.footer }" role="dialog" :aria-label="title">
        <header class="d-flex align-items-center justify-content-between gap-2 mb-3">
          <h2 class="h5 mb-0">{{ title }}</h2>
          <button type="button" class="btn btn-sm btn-outline-secondary" :disabled="busy" aria-label="Закрыть" @click="close">
            <AppIcon name="close" />
          </button>
        </header>
        <template v-if="$slots.footer">
          <div class="dialog-body"><slot /></div>
          <slot name="footer" />
        </template>
        <slot v-else />
      </section>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import AppIcon from './AppIcon.vue';

const props = defineProps<{ title: string; busy?: boolean; wide?: boolean }>();
const emit = defineEmits<{ close: [] }>();
function close() {
  if (!props.busy) emit('close');
}
</script>

<style scoped>
.lobby-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1100;
  display: grid;
  place-items: center;
  padding: 1rem;
  background: #04132bad;
}
.lobby-dialog {
  width: min(100%, 30rem);
  min-width: 0;
  max-height: calc(100dvh - 2rem);
  overflow: auto;
  overflow-wrap: anywhere;
  padding: 1.15rem;
  border: 1px solid var(--agp-border);
  border-radius: 1rem;
  background: var(--agp-surface);
  color: var(--agp-text);
  box-shadow: 0 1rem 3rem #04132b40;
}
.lobby-dialog.wide { width: min(100%, 51rem); }
.lobby-dialog.pinned { display: grid; grid-template-rows: auto minmax(0, 1fr) auto; overflow: hidden; }
.dialog-body { min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 2px 6px 2px 2px; }
@media (max-width: 700px), (max-height: 650px) {
  .lobby-backdrop:has(.pinned) { padding: .5rem; }
  .lobby-dialog.pinned { padding: .75rem; max-height: calc(100dvh - 1rem); }
  .lobby-dialog.pinned > header { margin-bottom: .5rem !important; }
}
.lobby-dialog header button { flex-shrink: 0; }
</style>
