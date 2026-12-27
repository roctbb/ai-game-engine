<template>
  <RouterLink
    v-if="competition.hosted_show && competition.status !== 'finished'"
    class="btn btn-primary"
    :to="{ name: 'competition-show', params: { competitionId: competition.competition_id } }"
  >
    <AppIcon name="play" />
    {{ staff ? 'Открыть экран ведущего' : competition.lineup_rules && competition.status !== 'completed' ? 'Выбор героя и показ' : 'Смотреть показ' }}
  </RouterLink>
</template>
<script setup lang="ts">
import type { CompetitionDto } from '../lib/api';
import AppIcon from './AppIcon.vue';
defineProps<{ competition: CompetitionDto; staff: boolean }>();
</script>
