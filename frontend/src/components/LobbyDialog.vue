<template>
  <Teleport to="body">
    <div class="lobby-backdrop" @click.self="close">
      <section v-dialog-focus="close" class="lobby-dialog" :class="{ wide }" role="dialog" :aria-label="title">
        <header class="d-flex align-items-center justify-content-between gap-2 mb-3">
          <h2 class="h5 mb-0">{{ title }}</h2>
          <button type="button" class="btn btn-sm btn-outline-secondary" :disabled="busy" aria-label="Закрыть" @click="close">
            <AppIcon name="close" />
          </button>
        </header>
        <slot />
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
.lobby-dialog header button { flex-shrink: 0; }
</style>
