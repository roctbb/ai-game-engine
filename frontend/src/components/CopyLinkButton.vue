<template>
  <div class="copy-link">
    <button class="btn" :class="primary ? 'btn-primary' : 'btn-sm btn-outline-primary'" type="button" @click="copy">
      <span aria-live="polite">{{ copied ? 'Ссылка скопирована' : label }}</span>
    </button>
    <label v-if="manual" class="small">
      Скопируйте ссылку вручную
      <input ref="field" class="form-control form-control-sm" readonly :value="url" @focus="field?.select()" />
    </label>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';
import { useRouter, type RouteLocationRaw } from 'vue-router';

const props = withDefaults(defineProps<{ to: RouteLocationRaw; label?: string; primary?: boolean }>(), {
  label: 'Скопировать ссылку',
});
const router = useRouter();
const url = computed(() => new URL(router.resolve(props.to).href, window.location.origin).href);
const manual = ref(false);
const copied = ref(false);
const field = ref<HTMLInputElement>();
watch(url, () => { manual.value = copied.value = false; });

async function copy() {
  const link = url.value;
  try {
    await navigator.clipboard.writeText(link);
    if (url.value === link) {
      copied.value = true;
      manual.value = false;
    }
  } catch {
    if (url.value !== link) return;
    copied.value = false;
    manual.value = true;
    await nextTick();
    field.value?.focus();
    field.value?.select();
  }
}
</script>

<style scoped>
.copy-link { display: grid; gap: .4rem; max-width: 100%; }
</style>
