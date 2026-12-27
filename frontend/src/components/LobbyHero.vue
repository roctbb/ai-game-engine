<template>
  <header class="lobby-hero">
    <GameArtwork :slug="slug" banner />
    <div class="room-summary">
      <RouterLink to="/lobbies">← Все лобби</RouterLink>
      <h1>{{ title }}</h1>
      <div class="room-info"><slot /></div>
    </div>
    <div v-if="$slots.actions" class="lobby-hero-actions"><slot name="actions" /></div>
  </header>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router';
import GameArtwork from './GameArtwork.vue';

defineProps<{ title: string; slug?: string }>();
</script>

<style scoped>
.lobby-hero {
  isolation: isolate;
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 1rem;
  padding: 1.4rem 1.65rem;
  min-height: 9.5rem;
  border-radius: 1rem;
  color: #fff;
  overflow-wrap: anywhere;
}
.room-summary {
  max-width: 44%;
  text-shadow: 0 1px 5px #061832;
}
.room-summary a, .room-info {
  color: #e2f4ff;
  font-size: .9rem;
  line-height: 1.5;
}
.room-summary a { text-underline-offset: .2em; }
.room-summary a:hover { color: #fff; }
h1 {
  margin: .4rem 0;
  color: inherit;
  font-size: clamp(1.45rem, 2.4vw, 2rem);
  line-height: 1.17;
  font-weight: 750;
}
.lobby-hero-actions {
  max-width: 37%;
  margin-left: auto;
}
@media (max-width: 1000px) {
  .lobby-hero { padding: 1.1rem; gap: .75rem; }
  .room-summary { max-width: 70%; }
  .lobby-hero-actions { max-width: 100%; margin-left: 0; }
}
@media (max-width: 700px) {
  .lobby-hero { padding: min(18vw, 5rem) 1rem 1rem; }
  .room-summary { max-width: 100%; }
  .room-summary a {
    display: inline-block;
    padding: .25rem .5rem;
    border-radius: .45rem;
    background: #05142ccb;
  }
}
</style>
