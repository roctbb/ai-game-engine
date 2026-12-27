<template>
  <section class="team-matches" :class="{ 'agp-card p-3': heading }" :aria-label="heading">
    <h2 v-if="heading" class="h5 mb-0">
      {{ heading }} <span v-if="matches.length" class="text-muted">· {{ matches.length }}</span>
    </h2>
    <p v-if="!matches.length" class="mt-2 mb-0 small text-muted">{{ empty }}</p>
    <CardLink v-for="match in matches" :key="match.id" :to="matchTarget(match)" class="match-line">
      <div>
        <small class="text-muted">{{ match.title }}<template v-if="match.playedAt"> · <MatchTime :value="match.playedAt" /></template>{{ match.finished ? '' : ' · ' + match.status }}</small>
        <div class="participants">
          <span v-for="team in match.teams" :key="team.id">
            <strong v-if="team.id === highlight">{{ team.name }}</strong>
            <template v-else>{{ team.name }}</template>
            <b v-if="team.score != null"> {{ team.score }}</b>
          </span>
        </div>
      </div>
      <span v-if="match.showId || match.runId" class="match-hint small">
        <AppIcon :name="match.showId || !match.finished ? 'play' : 'next'" />
        <template v-if="match.showId">Смотреть показ</template>
        <span v-else class="visually-hidden">{{ match.finished ? 'Повтор' : 'Смотреть матч' }}</span>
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
.participants {
  margin-top: 4px;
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
