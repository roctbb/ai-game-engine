<template>
  <div class="expandable-text">
    <p ref="box" :class="{ clipped: !open }" :id="id">{{ text }}</p>
    <button v-if="open || overflow" type="button" class="btn btn-link btn-sm p-0"
      :aria-expanded="open" :aria-controls="id" @click="open = !open">{{ open ? 'Свернуть' : 'Читать дальше' }}</button>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref, useId, watch } from 'vue';

const props = defineProps<{ text: string }>();
const id = useId();
const box = ref<HTMLElement>();
const overflow = ref(false);
const open = ref(false);
function measure() {
  if (box.value && !open.value) overflow.value = box.value.scrollHeight > box.value.clientHeight + 1;
}
const resize = new ResizeObserver(measure);
onMounted(() => { if (box.value) resize.observe(box.value); });
onUnmounted(() => resize.disconnect());
watch(() => props.text, () => { open.value = false; });
watch([open, () => props.text], measure, { flush: 'post' });
</script>

<style scoped>
p { overflow-wrap: anywhere; color: var(--agp-text-muted); margin: 0; }
.clipped { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
button { position: relative; z-index: 1; }
</style>
