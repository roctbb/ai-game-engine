<template>
  <time v-if="value && Number.isFinite(Date.parse(value))" :datetime="value" class="text-muted">
    {{ localTime.format(new Date(value)) }}
  </time>
</template>

<script lang="ts">
const localTime = new Intl.DateTimeFormat('ru-RU', {
  day: '2-digit', month: '2-digit', year: 'numeric',
  hour: '2-digit', minute: '2-digit', second: '2-digit',
});
</script>

<script setup lang="ts">
defineProps<{ value?: string | null }>();
</script>

<style scoped>
time {
  font-size: .8125rem;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
</style>
