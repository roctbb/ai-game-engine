<template>
  <RouterLink
    class="public-docs-link"
    :to="{ name: 'public-game-docs', params: { gameSlug }, query: { section } }"
    target="_blank"
    rel="noopener noreferrer"
    :title="label"
    :aria-label="label"
  >
    <AppIcon name="external" />
  </RouterLink>
</template>

<script setup lang="ts">
import { RouterLink } from 'vue-router';
import AppIcon from './AppIcon.vue';

defineProps<{ gameSlug: string; section?: string }>();
const label = 'Открыть правила без входа в новой вкладке';
</script>

<style scoped>
.public-docs-link {
  display: inline-grid;
  place-items: center;
  flex: none;
  width: 36px;
  height: 36px;
  border-radius: 8px;
  color: var(--agp-primary);
}
.public-docs-link:hover,
.public-docs-link:focus-visible {
  background: var(--agp-primary-soft);
}
</style>
