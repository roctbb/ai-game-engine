<template>
  <CardLink :to="canDecide || expandable ? undefined : target">
    <div class="match-heading">
      <div class="match-title">
        <span class="fw-semibold">
          Матч {{ number }}<template v-if="(match.attempt_number ?? 1) > 1"> · переигровка {{ match.attempt_number }}/3</template>
        </span>
        <MatchTime :value="match.played_at" />
      </div>
      <div class="match-actions">
        <span v-if="status" class="badge match-status">{{ status }}</span>
        <RouterLink v-if="target && (canDecide || expandable)" class="btn btn-sm btn-outline-secondary" :to="target">
          Открыть матч
        </RouterLink>
        <template v-else-if="target">
          <span class="visually-hidden">Открыть матч</span>
          <AppIcon name="next" class="text-muted" />
        </template>
        <button v-if="canDecide && requiresTieDecision(match)" type="button" class="btn btn-sm btn-outline-dark"
          :disabled="isAdvancing" @click="emit('resolve', match)">Решить ничью</button>
        <button v-else-if="canDecide" type="button" class="btn btn-sm btn-primary"
          :disabled="isAdvancing" @click="emit('retry', match.match_id)">Повторить матч</button>
      </div>
    </div>
    <slot />
  </CardLink>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { RouterLink, useRoute } from 'vue-router';
import type { CompetitionMatchDto } from '../lib/api';
import { requiresTieDecision } from '../lib/competitionPresentation';
import AppIcon from './AppIcon.vue';
import CardLink from './CardLink.vue';
import MatchTime from './MatchTime.vue';
import { INLINE_ROSTER_LIMIT } from './MatchRoster.vue';

const props = defineProps<{
  match: CompetitionMatchDto;
  number: number;
  status?: string;
  canModerate: boolean;
  isAdvancing: boolean;
}>();
const emit = defineEmits<{
  resolve: [match: CompetitionMatchDto];
  retry: [matchId: string];
}>();
const canDecide = computed(() => props.canModerate && props.match.status === 'awaiting_tiebreak');
const route = useRoute();
const expandable = computed(() => props.match.team_ids.length > INLINE_ROSTER_LIMIT);
const target = computed(() => {
  const { team_ids, run_ids_by_team } = props.match;
  const runId = team_ids.map(id => run_ids_by_team[id]).find(Boolean) || Object.values(run_ids_by_team)[0];
  return runId ? { name: 'run-watch', params: { runId }, query: { back: route.fullPath } } : undefined;
});
</script>

<style scoped>
.match-heading, .match-title, .match-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: .25rem .5rem;
}
.match-heading {
  justify-content: space-between;
  margin-bottom: .5rem;
}
.match-title {
  flex: 1 1 min-content;
  column-gap: .85rem;
}
.match-status {
  background: var(--agp-surface-soft);
  color: var(--agp-text-muted);
  font-weight: 500;
  font-size: .75rem;
}
@media (max-width: 480px) {
  .match-title { flex-direction: column; align-items: flex-start; }
}
</style>
