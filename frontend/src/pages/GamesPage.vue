<template>
  <section class="agp-grid games-page">
    <header class="agp-page-heading games-head">
      <h1 class="h3 mb-0">Игры · {{ sortedGames.length }}<template v-if="filtered"> из {{ lobbyGames.length }}</template></h1>
      <div v-if="canManageGameSources" class="games-head-actions">
        <RouterLink class="btn btn-primary" to="/admin/game-sources?add=1">Добавить игру</RouterLink>
        <RouterLink class="btn btn-outline-secondary" to="/admin/game-sources">Источники игр</RouterLink>
      </div>
      <div class="game-filters">
        <input v-model="query" type="search" class="form-control" aria-label="Поиск игр" placeholder="Название, тема или раздел" />
        <select class="form-select" v-model="players" aria-label="Игроков в матче">
          <option :value="0">Любое число игроков</option>
          <option v-for="size in groupSizes" :key="size" :value="size">
            {{ size }} {{ countWord(size, 'игрок', 'игрока', 'игроков') }}
          </option>
        </select>
        <span class="text-muted small">Темы · {{ topicCount }}</span>
        <button v-if="filtered" type="button" class="btn btn-outline-secondary" @click="query = ''; players = 0">Сбросить</button>
      </div>
    </header>

    <article v-if="errorMessage" class="agp-card p-3 text-danger">{{ errorMessage }}</article>
    <LoadingSkeleton v-if="isLoading" :count="8" label="Загрузка игр…" />

    <section v-if="!isLoading" class="games-card-grid">
      <article v-for="game in sortedGames" :key="game.game_id" class="agp-card game-card">
        <GameArtwork :slug="game.slug" />
        <div class="game-row-main px-3">
          <div class="d-flex gap-2 flex-wrap mb-2">
            <span class="agp-pill agp-pill--neutral">{{ modeLabel(game.mode) }}</span>
            <span v-if="game.difficulty" class="agp-pill agp-pill--neutral">{{ difficultyLabel(game.difficulty) }}</span>
            <span v-if="game.learning_section" class="agp-pill agp-pill--primary">{{ game.learning_section }}</span>
          </div>
          <h2 class="h6 mb-0">{{ game.title }}</h2>
          <p class="small text-muted mb-0 game-description">{{ game.description || 'Описание пока не заполнено.' }}</p>
          <div class="game-meta-strip">
            <div>
              <span>Роли</span>
              <strong class="mono">{{ gameRoleCount(game) }}</strong>
            </div>
            <div>
              <span>Матч</span>
              <strong class="mono">{{ matchBoundsLabel(game) }}</strong>
            </div>
            <div>
              <span>Версий</span>
              <strong class="mono">{{ game.versions.length }}</strong>
            </div>
          </div>
          <details v-if="game.topics.length || learningRoutes.has(game.slug)" class="small">
            <summary>Подробнее</summary>
            <LearningRouteHint :slug="game.slug" class="mt-2" />
            <div class="d-flex gap-1 flex-wrap mt-2">
              <span v-for="topic in game.topics" :key="topic" class="agp-topic-chip">{{ topic }}</span>
            </div>
          </details>
        </div>
        <RouterLink class="px-3 pb-3 small fw-semibold game-doc-link"
          :aria-label="'Документация · ' + game.title"
          :to="{ name: 'game-docs', params: { gameId: game.game_id }, query: { from: 'games' } }"
          target="_blank" rel="noopener noreferrer">Документация ↗</RouterLink>
      </article>
      <article v-if="!sortedGames.length" class="agp-card p-4 text-muted">
        <div class="agp-empty-state">{{ filtered ? 'Нет игр с такими параметрами.' : 'Игры для лобби пока не подключены.' }}</div>
      </article>
    </section>
  </section>
</template>

<script setup lang="ts">
import LearningRouteHint from '../components/LearningRouteHint.vue';
import { acceptsPlayers, matchesCatalog } from '../lib/taskCatalog';
import { countWord } from '../lib/countWord';
import { learningRoutes, routeOrder } from '../lib/learningRoutes';
import GameArtwork from '../components/GameArtwork.vue';
import LoadingSkeleton from '../components/LoadingSkeleton.vue';
import { computed, onMounted, ref } from 'vue';
import { RouterLink } from 'vue-router';

import { listGames, type GameDto, type GameMode } from '../lib/api';
import { useSessionStore } from '../stores/session';

const sessionStore = useSessionStore();
const games = ref<GameDto[]>([]);
const isLoading = ref(false);
const errorMessage = ref('');

const canManageGameSources = computed(() => sessionStore.role === 'teacher' || sessionStore.role === 'admin');
const query = ref('');
const players = ref(0);
const filtered = computed(() => Boolean(query.value.trim() || players.value));
const lobbyGames = computed(() => games.value.filter(game => game.mode !== 'single_task'));
const topicCount = computed(() => new Set(lobbyGames.value.flatMap(game => game.topics)).size);
const groupSizes = computed(() => {
  const sizes = new Set<number>();
  for (const game of lobbyGames.value) {
    const min = game.min_players_per_match ?? 2;
    for (let size = min; size <= (game.max_players_per_match ?? min); size++) sizes.add(size);
  }
  return [...sizes].sort((a, b) => a - b);
});
const sortedGames = computed(() =>
  lobbyGames.value
    .filter(game => acceptsPlayers(game, players.value) && matchesCatalog(game, query.value))
    .sort((a, b) => routeOrder(a, b) || a.title.localeCompare(b.title, 'ru')),
);

function modeLabel(mode: GameMode): string {
  if (mode === 'multiplayer' || mode === 'small_match' || mode === 'massive_lobby') return 'мультиплеер';
  return 'лобби';
}

function matchBoundsLabel(game: GameDto): string {
  const min = game.min_players_per_match ?? 2;
  const max = game.max_players_per_match ?? min;
  return min === max ? String(min) : `${min}-${max}`;
}

function gameRoleCount(game: GameDto): number {
  return game.versions.find((version) => version.version_id === game.active_version_id)?.required_slot_keys.length
    ?? game.versions[0]?.required_slot_keys.length
    ?? 0;
}

function difficultyLabel(difficulty: GameDto['difficulty']): string {
  if (difficulty === 'easy') return 'легкая';
  if (difficulty === 'medium') return 'средняя';
  if (difficulty === 'hard') return 'сложная';
  return difficulty ?? '';
}

onMounted(async () => {
  isLoading.value = true;
  try {
    games.value = await listGames();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось загрузить игры';
  } finally {
    isLoading.value = false;
  }
});
</script>

<style scoped>
.games-head { align-items: center; }
.game-filters {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  gap: .75rem;
  flex-wrap: wrap;
}
.game-filters input { flex: 1 1 16rem; max-width: 32rem; }
.game-filters select { width: auto; }
.game-card { position: relative; }
.game-card:has(.game-doc-link:is(:hover, :focus-visible)) { border-color: var(--agp-primary); }
.game-doc-link::after { content: ''; position: absolute; inset: 0; }
.game-card details { position: relative; z-index: 1; }
.game-card summary { color: var(--agp-primary); width: fit-content; }
@media (max-width: 760px) {
  .games-head-actions { grid-row: auto; }
}
</style>
