<template>
  <label class="d-grid gap-1">
    <span class="small">Показ матчей</span>
    <select v-model="mode" class="form-select" :class="{ 'form-select-sm': small }">
      <option value="hosted">С ведущим</option>
      <option value="sequential">Матчи по очереди</option>
      <option value="instant">Сразу результаты</option>
    </select>
    <small v-if="mode === 'hosted' && closedLineups" class="text-muted">
      Вы открываете выбор героев. После расчёта матча вы запускаете показ.
    </small>
    <small v-else-if="mode === 'hosted'" class="text-muted">
      Арена заранее рассчитает матчи раунда. Вы запускаете показ каждой игры. Счёт откроется в конце.
    </small>
  </label>
</template>

<script setup lang="ts">
import type { CompetitionPresentationMode } from '../lib/api';
defineProps<{ small?: boolean; closedLineups?: boolean }>();
const mode = defineModel<CompetitionPresentationMode>({ required: true });
</script>
