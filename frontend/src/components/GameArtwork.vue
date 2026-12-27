<template>
  <div class="game-art" :class="{ 'game-art--banner': banner }" aria-hidden="true">
    <img
      v-if="source && failed !== source"
      :key="source"
      :src="source"
      :loading="banner ? 'eager' : 'lazy'"
      alt=""
      decoding="async"
      @error="failed = source"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';

const props = defineProps<{ slug?: string; banner?: boolean }>();
// Vite fingerprints the files. Only URLs are imported, images load on demand.
const artwork = import.meta.glob<string>('../assets/lobbies/*.webp', {
  eager: true,
  query: '?url',
  import: 'default',
});
const failed = ref<string>();
const source = computed(() => {
  const base = `../assets/lobbies/${props.slug}`;
  return (!props.banner && artwork[base + '.card.webp']) || artwork[base + '.webp'];
});
</script>

<style scoped>
.game-art {
  aspect-ratio: 2.45;
  background:
    url('/arena-bot.svg') center / auto 47% no-repeat,
    radial-gradient(ellipse at 70% 0, #267982, transparent 80%), linear-gradient(120deg, #162e5a, #283968);
  overflow: hidden;
  pointer-events: none;
  user-select: none;
}
.game-art img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: 58% center;
}
.game-art--banner {
  position: absolute;
  inset: 0;
  z-index: -1;
  aspect-ratio: auto;
  border-radius: inherit;
  background: linear-gradient(115deg, #10274c, #16435b);
}
.game-art--banner img {
  width: min(52%, 33rem);
  margin-inline: auto;
  object-position: 55% 24%;
  mask-image: linear-gradient(90deg, transparent, #0005 16%, #000 39% 68%, transparent);
}
@media (max-width: 1000px) {
  .game-art--banner img {
    width: 100%;
    mask-image: linear-gradient(90deg, #0001, #0003 34%, #000d 70%, #0005);
  }
}
@media (max-width: 700px) {
  .game-art--banner img {
    height: min(41vw, 11rem);
    object-position: 56% 32%;
    mask-image: linear-gradient(#000 15%, #0009 56%, transparent);
  }
}
</style>
