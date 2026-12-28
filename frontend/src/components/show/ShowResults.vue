<template>
  <template v-if="phase === 'result'">
    <div class="show-kicker">{{ resultLabel }}</div>
    <h1>{{ resultHeadline }}</h1>
    <div class="show-ledger show-by-match" role="table" :aria-label="view.title">
      <div class="show-line show-label" role="row">
        <span role="columnheader" aria-label="Место"></span>
        <span role="columnheader">{{ view.series ? 'Команда' : 'Участник' }}</span>
        <span role="columnheader">Счёт в игре</span>
        <span role="columnheader">{{ view.series ? 'Очки за матч' : 'Итог' }}</span>
      </div>
      <div
        v-for="(id, i) in view.order"
        :key="id"
        class="show-line entry"
        role="row"
        :style="{ '--i': Math.min(7, view.order.length - i - 1) }"
        :class="{
          winner: view.series ? view.leaders.includes(id) : view.match.advanced_team_ids.includes(id),
        }"
      >
        <span class="show-place" role="cell">{{ view.match.placements_by_team[id] || '—' }}</span>
        <span class="show-id" role="rowheader"><TeamBadge :symbol="view.crest(id)" :index="view.badge(id)" />{{ view.name(id) }}</span>
        <span role="cell">{{ numberLabel(view.match.scores_by_team[id] ?? 0) }}</span>
        <b v-if="view.series" role="cell" class="show-gain"
          >+{{ numberLabel(view.show.points_by_team[id] ?? 0) }}</b
        >
        <span v-else role="cell" class="show-stat">{{ resultStatus(id) }}</span>
      </div>
    </div>
    <div v-if="note" class="show-note">{{ note }}</div>
  </template>
  <template v-else-if="phase === 'podium'">
    <div class="show-kicker">Все матчи сыграны</div>
    <h1>
      {{
        view.winners.length > 1
          ? 'Победители турнира'
          : view.series
            ? 'Пьедестал турнира'
            : 'Победитель турнира'
      }}
    </h1>
    <div class="show-perf" :class="{ 'many-medals': view.medals.length > 3 }">
      <div
        v-for="row in view.medals"
        :key="row.id"
        class="show-tier"
        :class="{ best: row.rank === 1 }"
        :style="{
          '--i': lastRank - row.rank,
          '--height': 135 - row.rank * 27 + 'px',
          '--metal': metals[row.rank - 1],
        }"
      >
        <TeamBadge :symbol="view.crest(row.id)" :index="view.badge(row.id)" />
        <strong>{{ view.name(row.id) }}</strong>
        <span class="show-points" v-if="row.points !== null">{{ pointsLabel(row.points) }}</span>
        <div class="show-step">{{ row.rank }}</div>
      </div>
    </div>
    <div v-if="view.tieNote || view.winners.length > 1" class="show-note show-late">
      {{ view.tieNote || sharedVictory(view.winners.length, view.series) }}
    </div>
  </template>
  <template v-else>
    <div class="show-kicker">{{ caption }}</div>
    <h1>{{ final ? 'Итоги турнира' : view.series ? 'Положение команд' : 'Участники раунда' }}</h1>
    <div v-if="view.series" class="show-ledger" role="table" aria-label="Положение команд">
      <div class="show-line show-label" role="row">
        <span role="columnheader" aria-label="Место"></span>
        <span role="columnheader">Команда</span><span role="columnheader">Матчи</span>
        <span role="columnheader">{{ totals ? 'Сумма за матчи' : 'За игру' }}</span>
        <span role="columnheader">Очки</span>
      </div>
      <div
        v-for="(row, i) in view.table"
        :key="row.team_id"
        class="show-line entry"
        role="row"
        :class="{ winner: row.rank === 1 && row.played }"
        :style="{ '--i': Math.min(7, i) }"
      >
        <span class="show-place" role="cell">{{ row.played ? row.rank : '—' }}</span>
        <span class="show-id" role="rowheader">
          <TeamBadge :symbol="view.crest(row.team_id)" :index="view.badge(row.team_id)" /> {{ view.name(row.team_id) }}
          <small
            v-if="!totals && view.movement(row.team_id)"
            :class="view.movement(row.team_id) > 0 ? 'show-rise' : 'show-fall'"
          >
            {{ view.movement(row.team_id) > 0 ? '↑' : '↓' }}{{ Math.abs(view.movement(row.team_id)) }}
          </small>
        </span>
        <span class="show-stat" role="cell">{{ row.played }} / {{ view.scheduled(row.team_id) }}</span>
        <span role="cell" v-if="totals">{{ numberLabel(row.score) }}</span>
        <span role="cell" v-else-if="row.team_id in view.show.points_by_team" class="show-gain"
          >+{{ numberLabel(view.show.points_by_team[row.team_id]) }}</span
        >
        <span role="cell" class="show-stat" v-else>—</span>
        <b role="cell">{{ numberLabel(row.points) }}</b>
      </div>
    </div>
    <div v-else class="show-ledger show-knockout" role="table" aria-label="Результаты раунда">
      <div class="show-line show-label" role="row">
        <span role="columnheader"></span> <span role="columnheader">Участник</span
        ><span role="columnheader">Раунд</span><span role="columnheader">Итог</span>
      </div>
      <div
        v-for="row in view.elimination"
        :key="row.id"
        class="show-line"
        role="row"
        :class="{ winner: row.winner }"
      >
        <span role="cell"><AppIcon v-if="row.advanced" :name="row.winner ? 'trophy' : 'check'" /></span>
        <span class="show-id" role="rowheader"
          ><TeamBadge :symbol="view.crest(row.id)" :index="view.badge(row.id)" /> {{ view.name(row.id) }}</span
        >
        <span role="cell">{{ row.round }}</span>
        <span role="cell" :class="row.advanced ? 'show-gain' : 'show-stat'">{{ row.status }}</span>
      </div>
    </div>
    <div v-if="final && view.series" class="show-note">
      При равенстве очков сравниваем сумму игровых счетов. При полном равенстве команды делят место.
    </div>
  </template>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import AppIcon from '../AppIcon.vue';
import TeamBadge from './TeamBadge.vue';
import { numberLabel, pointsLabel, scoreGap, sharedVictory, type ShowView } from '../../lib/competitionShow';
const props = defineProps<{ view: ShowView }>();
const phase = computed(() => props.view.show.phase);
const final = computed(() => phase.value === 'final');
const totals = computed(() => final.value || phase.value === 'review');
const metals = ['#ffdf76', '#dbeaf8', '#efb78d'];
const lastRank = computed(() => Math.max(...props.view.medals.map((row) => row.rank), 1));
const caption = computed(() => {
  const v = props.view;
  if (final.value || phase.value === 'review') return v.competition.title;
  return (
    (v.series ? '' : 'Раунд ' + v.round.round_index + ' · ') +
    'После матча ' +
    v.ordinal +
    ' из ' +
    v.games.length
  );
});
const resultLabel = computed(() => {
  const v = props.view;
  if (v.series) return (v.leaders.length === 1 ? 'Победитель матча ' : 'Ничья в матче ') + v.ordinal;
  return 'Раунд ' + v.round.round_index + ' · Матч ' + v.ordinal;
});
const resultHeadline = computed(() => {
  const v = props.view;
  if (v.match.replay_match_id) return 'Ничья. Будет переигровка';
  if (!v.series) return v.match.advanced_team_ids.map(v.name).join(' · ');
  return v.leaders.length === 1 ? v.name(v.leaders[0]) : 'Общее первое место';
});
function resultStatus(id: string) {
  const v = props.view;
  if (v.match.replay_match_id) return 'Повтор';
  return v.match.advanced_team_ids.includes(id) ? (v.finished ? 'Победа' : 'Дальше') : 'Выбыл';
}
const note = computed(() => {
  const v = props.view;
  if (!v.series)
    return v.match.replay_match_id
      ? 'Участники поменяются местами'
      : v.finished
        ? 'Финальный матч завершён'
        : 'Отмеченные участники проходят дальше';
  if (v.leaders.length > 1)
    return 'Каждая команда на первом месте получает ' + pointsLabel(v.show.points_by_team[v.leaders[0]]);
  const [a, b] = v.order;
  if (!a || !b || v.match.scores_by_team[a] == null || v.match.scores_by_team[b] == null) return '';
  const gap = v.match.scores_by_team[a] - v.match.scores_by_team[b];
  return gap > 0 ? 'Отрыв от второго места · ' + scoreGap(gap) : '';
});
</script>
