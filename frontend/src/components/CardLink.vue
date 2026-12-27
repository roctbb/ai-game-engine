<template>
  <component :is="to ? RouterLink : 'article'" v-bind="to ? { to, class: 'agp-card-link' } : {}">
    <slot />
  </component>
</template>

<script setup lang="ts">
import { RouterLink, type RouteLocationRaw } from 'vue-router';

defineProps<{ to?: RouteLocationRaw }>();
</script>
