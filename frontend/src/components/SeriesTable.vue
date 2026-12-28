<template>
  <article class="agp-card p-3">
    <h2 class="h5">{{ competition.winner_team_ids.length ? 'Итоги серии' : 'Положение команд' }}</h2>
    <div class="table-responsive">
      <table class="table align-middle mb-0">
        <thead>
          <tr>
            <th><span class="rank-long">Место</span><span class="rank-short" aria-label="Место">№</span></th>
            <th>Команда</th>
            <th>Матчи</th>
            <th>Очки</th>
            <th>Сумма за матчи</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in competition.standings"
            :key="row.team_id"
            :class="{ 'series-winner': competition.winner_team_ids.includes(row.team_id) }"
          >
            <td>
              {{ row.played ? row.rank : '—' }}
              <span v-if="competition.winner_team_ids.includes(row.team_id)" class="winner-mark">
                <AppIcon name="trophy" /><span class="visually-hidden">Победитель</span>
              </span>
            </td>
            <th scope="row">
              <span class="series-team">
                <TeamCrest :symbol="competition.participant_crests?.[row.team_id]" />
                <span>{{ competition.participant_names?.[row.team_id] || row.team_id }}</span>
              </span>
            </th>
            <td>{{ row.played }}<span class="series-total"> / </span>{{ Math.min(competition.match_size, competition.entrants.length) }}</td>
            <td>
              <strong>{{ row.points.toLocaleString('ru') }}</strong>
            </td>
            <td>{{ row.score }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <details class="small text-muted mt-2">
      <summary>Как считаются очки</summary>
      <p class="mb-0 mt-1">
        В каждом матче команда получает 1 очко за каждого соперника, занявшего место ниже, и ½ очка за каждого, с кем разделила место.
        При равенстве очков выше команда с большей суммой игровых счетов. Если и она одинакова, команды делят место.
      </p>
    </details>
  </article>
</template>
<script setup lang="ts">
import TeamCrest from './TeamCrest.vue';
import AppIcon from './AppIcon.vue';
import type { CompetitionDto } from '../lib/api';
defineProps<{ competition: CompetitionDto }>();
</script>
<style scoped>
.table tbody th {
  color: var(--agp-text);
  font-size: inherit;
}
.series-winner > * {
  background: var(--arena-success-soft);
  color: var(--agp-text);
  font-weight: 600;
}
.series-winner > :first-child {
  box-shadow: inset 3px 0 var(--agp-success);
}
.winner-mark {
  color: var(--agp-success);
  margin-left: .25rem;
}
.series-team { display: flex; align-items: center; gap: .55rem; overflow-wrap: anywhere; }
.series-team .team-crest { width: 1.65rem; }
.table { font-variant-numeric: tabular-nums; }
.table tr > :first-child { width: 5rem; white-space: nowrap; }
.table tr > :nth-child(n + 3) { text-align: right; width: 13%; white-space: nowrap; }
.rank-short { display: none; }
@media (max-width: 600px) {
  .table tr > * { font-size: .79rem; padding: .6rem .25rem; }
  .table tr > :first-child { width: 1.7rem; }
  .table tr > :nth-child(n + 3) { width: 1%; }
  .series-team { gap: .3rem; }
  .series-team .team-crest { width: 1.25rem; }
  .series-total { letter-spacing: -.05em; }
  .rank-long, .winner-mark svg { display: none; }
  .rank-short { display: inline; }
}
</style>
