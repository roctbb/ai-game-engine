<template>
  <div v-if="step" class="small border-start border-3 border-primary ps-2">
    <strong class="d-block">{{ step.label }}</strong>
    {{ step.hint }}
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { learningRoutes } from '../lib/learningRoutes';

const props = defineProps<{ slug: string }>();
const step = computed(() => learningRoutes.get(props.slug));
</script>
