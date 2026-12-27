<template>
  <section class="agp-card p-3" aria-label="Турниры">
    <h2 class="h5 mb-0">Турниры <span v-if="tournaments.length" class="text-muted">· {{ tournaments.length }}</span></h2>
    <p v-if="!tournaments.length" class="mt-2 mb-0 small text-muted">Команда ещё не участвовала в турнире.</p>
    <article v-for="cup in tournaments" :key="cup.id" class="cup">
      <h3 class="m-0">
        <button type="button" class="cup-toggle" :aria-expanded="selected === cup.id" @click="toggle(cup.id)">
          <AppIcon name="trophy" />
          <span class="cup-title">
            <strong>{{ cup.title }}</strong>
            <small class="text-muted">{{ cup.date ? cup.date + ' · ' : '' }}{{ cup.matches.length }}
              {{ countWord(cup.matches.length, 'матч', 'матча', 'матчей') }}</small>
          </span>
          <span class="cup-result">{{ cup.result }}</span>
          <AppIcon class="caret" name="next" />
        </button>
      </h3>
      <div v-if="selected === cup.id" class="cup-body">
        <TeamMatchList :matches="cup.matches" :highlight="teamId" />
        <RouterLink class="d-inline-block mt-3" :to="'/competitions/' + cup.id">Открыть турнир →</RouterLink>
      </div>
    </article>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { countWord } from '../lib/countWord';
import type { TeamTournament } from '../lib/teamLobby';
import AppIcon from './AppIcon.vue';
import TeamMatchList from './TeamMatchList.vue';

defineProps<{ tournaments: TeamTournament[]; teamId: string }>();
const route = useRoute();
const router = useRouter();
const selected = computed(() => route.query.tournament);
function toggle(id: string) {
  void router.replace({ query: { ...route.query, tournament: selected.value === id ? undefined : id } });
}
</script>

<style scoped>
.cup { margin-top: 12px; border: 1px solid var(--agp-border); border-radius: 9px; }
.cup-toggle {
  display: flex; align-items: center; gap: 12px; width: 100%; padding: 12px;
  color: inherit; background: transparent; text-align: left; border: 0; border-radius: 8px;
  font-size: 15px; line-height: 1.4; font-weight: 500;
}
.cup-toggle:hover, .cup-toggle[aria-expanded='true'] { background: var(--agp-surface-soft); }
.cup-toggle:focus-visible { outline: 2px solid var(--agp-primary); }
.cup-toggle svg { color: var(--agp-primary); flex-shrink: 0; }
.cup-title { display: grid; flex: 1; min-width: 0; overflow-wrap: anywhere; gap: 3px; }
.cup-result { font-size: 13px; font-weight: 600; }
.cup-toggle[aria-expanded='true'] .caret { transform: rotate(90deg); }
.cup-body { padding: 0 12px 12px; }
@media (max-width: 540px) {
  .cup-toggle { display: grid; grid-template-columns: auto 1fr auto; gap: 4px 10px; }
  .cup-result { grid-column: 2; }
  .caret { grid-column: 3; grid-row: 1 / 3; }
}
</style>
