<template>
  <button ref="button" type="button" class="editor-focus" :aria-pressed="expanded"
    :aria-label="label" :title="label" @click="expanded = !expanded">
    <AppIcon :name="expanded ? 'restore' : 'expand'" />
  </button>
</template>
<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import AppIcon from './AppIcon.vue';
const expanded = defineModel<boolean>({ required: true });
const button = ref<HTMLButtonElement>();
const label = computed(() => expanded.value ? 'Свернуть редактор' : 'Редактор на весь экран');
const mobile = window.matchMedia('(max-width: 900px)');
function resize() { if (!mobile.matches) expanded.value = false; }
function escape(e: KeyboardEvent) {
  if (e.key !== 'Escape' || !expanded.value || e.defaultPrevented ||
      document.querySelector('[role="dialog"],dialog[open],.cm-tooltip-autocomplete')) return;
  expanded.value = false;
  button.value?.focus({ preventScroll: true });
}
watch(expanded, (active, _, cleanup) => {
  if (!active) return;
  window.addEventListener('keydown', escape);
  cleanup(() => window.removeEventListener('keydown', escape));
});
onMounted(() => mobile.addEventListener('change', resize));
onUnmounted(() => {
  mobile.removeEventListener('change', resize);
  if (expanded.value) expanded.value = false;
});
</script>
<style>
.editor-focus { display: none; }
@media (max-width: 900px) {
  button.editor-focus {
    display: inline-grid; place-items: center; flex: none; width: 36px; height: 36px;
    background: var(--agp-surface); color: var(--agp-primary); padding: 0;
    border-radius: .5rem; border: 1px solid var(--agp-border);
  }
  .editor-focus:active, .editor-focus[aria-pressed='true'] { background: var(--agp-primary-soft); }
  body:has(.expanded-editor) { overflow: hidden; }
  body .expanded-editor.expanded-editor {
    position: fixed !important; inset: 0 !important; z-index: 980 !important;
    background: var(--agp-surface); border: 0; border-radius: 0;
    width: 100% !important; height: 100dvh !important; min-height: 0 !important;
    max-height: 100dvh !important; display: flex !important; flex-direction: column !important;
    padding: max(6px, env(safe-area-inset-top)) 6px max(6px, env(safe-area-inset-bottom)) !important;
    overflow: auto; overscroll-behavior: contain;
  }
  body .expanded-editor .agp-code-editor { flex: 1 1 0% !important; min-height: 10rem !important; }
  body .expanded-editor .cm-editor { height: 100% !important; min-height: 0 !important; }
}
</style>
