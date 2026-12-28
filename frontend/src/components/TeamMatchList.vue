<template>
  <section class="team-matches" :class="{ 'agp-card p-3': heading }" :aria-label="heading">
    <h2 v-if="heading" class="h5 mb-0">
      {{ heading }} <span v-if="matches.length" class="text-muted">· {{ matches.length }}</span>
    </h2>
    <p v-if="!matches.length" class="mt-2 mb-0 small text-muted">{{ empty }}</p>
    <CardLink v-for="match in matches" :key="match.id" :to="matchTarget(match)" class="match-line">
      <div>
        <small class="text-muted">{{ match.title }}<template v-if="match.playedAt"> · <MatchTime :value="match.playedAt" /></template>{{ match.finished ? '' : ' · ' + match.status }}</small>
        <div class="participants" :class="{ pair: match.teams.length === 2 }">
          <span v-for="team in match.teams" :key="team.id">
            <strong v-if="team.id === highlight || team.id === match.ownTeamId">{{ team.name }}</strong>
            <span v-else>{{ team.name }}</span>
            <small v-if="team.id === match.ownTeamId" class="text-muted">вы</small>
            <b v-if="team.score != null">{{ team.score }}</b>
          </span>
        </div>
      </div>
      <strong v-if="match.outcome" class="small"
        :class="match.outcome === 'Победа' ? 'text-success' : match.outcome === 'Поражение' ? 'text-danger' : 'text-muted'">
        {{ match.outcome }}
      </strong>
      <span v-if="match.showId || match.runId" class="match-hint small">
        <AppIcon :name="match.showId || !match.finished ? 'play' : 'next'" />
        <template v-if="match.showId">Смотреть показ</template>
        <span v-else>{{ match.finished ? 'Повтор' : 'Смотреть' }}</span>
      </span>
    </CardLink>
  </section>
</template>

<script setup lang="ts">
import { useRoute } from 'vue-router';
import type { MatchRow } from '../lib/teamLobby';
import CardLink from './CardLink.vue';
import MatchTime from './MatchTime.vue';
import AppIcon from './AppIcon.vue';
defineProps<{ heading?: string; empty?: string; matches: MatchRow[]; highlight?: string }>();
const route = useRoute();

function matchTarget(match: MatchRow) {
  if (match.showId) return { name: 'competition-show', params: { competitionId: match.showId } };
  if (match.runId) return { name: 'run-watch', params: { runId: match.runId }, query: { back: route.fullPath } };
}
</script>

<style scoped>
.team-matches {
  min-width: 0;
}
.match-line,
.participants {
  display: flex;
  align-items: center;
  gap: 4px 14px;
  flex-wrap: wrap;
}
.match-line {
  justify-content: space-between;
  padding: 10px 6px;
  margin-top: 4px;
  border-top: 1px solid var(--agp-border);
}
.match-line > div {
  flex: 1 1 180px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.participants { margin-top: 4px; }
.participants > span { display: flex; align-items: baseline; gap: .35rem; min-width: 0; }
.participants.pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  max-width: 46rem;
  gap: 0;
}
.pair > span + span { padding-left: .75rem; border-left: 1px solid var(--agp-border); }
.pair b { margin-inline: auto .75rem; }
.team-matches { container-type: inline-size; }
@container (max-width: 560px) {
  .match-line > div { flex-basis: 100%; }
  .participants.pair { grid-template-columns: 1fr; row-gap: .3rem; }
  .pair > span + span { padding-left: 0; border: 0; }
  .match-hint { margin-left: auto; min-height: 36px; }
}
.participants b {
  margin-left: 4px;
  color: var(--agp-primary);
  font-variant-numeric: tabular-nums;
}
.match-hint {
  color: var(--agp-primary);
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
</style>
