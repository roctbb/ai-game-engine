<template>
  <section class="agp-grid attempts-page">
    <ArenaTutor v-if="game" :game-id="game.game_id" rules-only slot="rules" code="" />
    <header class="attempts-hero">
      <div>
        <h1 class="h3 mb-1">История попыток</h1>
        <p v-if="game" class="text-muted mb-0">
          {{ game.title }}
        </p>
        <p v-if="appliedFilters" class="small mb-0 mt-1 text-primary">{{ appliedFilters }}</p>
      </div>
      <div class="attempts-hero-actions">
        <RouterLink v-if="game" :to="`/tasks/${game.game_id}`" class="btn btn-outline-secondary">К задаче</RouterLink>
        <button class="btn btn-outline-secondary" :disabled="isLoading" @click="loadAttempts">
          {{ isLoading ? 'Обновление...' : 'Обновить' }}
        </button>
      </div>
    </header>

    <LoadingSkeleton v-if="isGameLoading" :count="1" layout="list" label="Загрузка задачи…" />
    <article v-else-if="gameError" class="agp-card p-3 text-danger">{{ gameError }}</article>

    <form v-if="game" class="agp-card p-3 attempts-filter-panel" @submit.prevent="applyFilters">
      <label class="small">Статус
        <select v-model="statusFilter" class="form-select mt-1" @change="applyFilters">
          <option value="">Любой</option>
          <option v-for="(label, value) in statusLabels" :key="value" :value="value">{{ label }}</option>
        </select>
      </label>
      <button type="button" class="btn btn-outline-secondary toggle-filters" :aria-expanded="filtersOpen"
        aria-controls="attempt-filters" @click="filtersOpen = !filtersOpen">Фильтры</button>
      <div id="attempt-filters" class="extra-filters" :class="{ opened: filtersOpen }">
        <label v-if="canManage" class="small">Пользователь
          <input v-model.trim="requestedBy" class="form-control mt-1" placeholder="Имя пользователя" />
        </label>
        <label class="small mobile-limit">На странице
          <input v-model.number="limit" class="form-control mt-1" type="number" min="5" max="100" />
        </label>
        <button type="submit" class="btn btn-primary" :disabled="isLoading">Применить</button>
        <button type="button" class="btn btn-outline-secondary" :disabled="isLoading" @click="resetFilters">Сбросить</button>
      </div>
    </form>

    <div v-if="game" class="attempts-summary" aria-label="Сводка текущей страницы">
      <strong>На этой странице</strong>
      <span>Попытки · {{ attempts.length }}</span>
      <span>Решено · {{ solvedCount }}</span>
      <span>В работе · {{ activeCount }}</span>
      <span>Лучший результат · {{ bestScore ?? '—' }}</span>
    </div>

    <article v-if="attemptsError" class="agp-card p-3 text-danger">{{ attemptsError }}</article>

    <article v-if="game" class="agp-card p-3">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
        <h2 class="h6 mb-0">Попытки · {{ attempts.length }}</h2>
        <div class="attempts-pager">
          <label class="desktop-limit small">На странице
            <input v-model.number="limit" class="form-control form-control-sm" type="number" min="5" max="100" @change="applyFilters" />
          </label>
          <template v-if="offset || hasNext">
          <span class="small text-muted">страница {{ currentPage }}</span>
          <button class="btn btn-sm btn-outline-secondary" :disabled="isLoading || offset === 0" @click="prevPage">Назад</button>
          <button class="btn btn-sm btn-outline-secondary" :disabled="isLoading || !hasNext" @click="nextPage">Вперёд</button>
          </template>
        </div>
      </div>

      <LoadingSkeleton v-if="isLoading && attempts.length === 0" :count="3" layout="list" label="Загрузка попыток…" />
      <div v-else-if="attempts.length === 0" class="agp-empty-state agp-empty-state--compact">Попытки не найдены.</div>
      <template v-else>
      <div class="table-responsive attempts-desktop-list">
        <table class="table table-sm align-middle mb-0 attempts-table">
          <thead>
            <tr>
              <th v-if="canManage">Пользователь</th>
              <th>Статус</th>
              <th>Счёт</th>
              <th>Время</th>
              <th v-if="canManage">Детали</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="attempt in attempts" :key="attempt.run_id">
              <td v-if="canManage" class="small">{{ attempt.requested_by }}</td>
              <td>
                <span class="attempt-status" :class="'attempt-status--' + attemptPresentation(attempt).tone">
                  <span aria-hidden="true">{{ attemptPresentation(attempt).icon }}</span> {{ attemptPresentation(attempt).label }}
                </span>
                <div v-if="canManage && attemptReason(attempt)" class="small mt-1 reason">{{ attemptReason(attempt) }}</div>
              </td>
              <td class="mono small">{{ attemptScore(attempt) }}</td>
              <td class="small">{{ formatTime(attempt.finished_at || attempt.created_at) }}</td>
              <td v-if="canManage">
                <details class="small">
                  <summary class="text-muted">Подробнее</summary>
                  <RunReasonBadge v-if="attempt.error_message" :reason="attempt.error_message" />
                  <span class="mono small">{{ attempt.run_id }}</span>
                </details>
              </td>
              <td><div class="d-flex gap-1 justify-content-end">
                <RouterLink :to="attemptLink(attempt)" class="btn btn-sm btn-outline-secondary">Разобрать</RouterLink>
                <button
                  v-if="canManage"
                  class="btn btn-sm btn-outline-dark"
                  :disabled="logsLoadingRunId === attempt.run_id"
                  @click="showLogs(attempt.run_id)"
                >
                  {{ logsLoadingRunId === attempt.run_id ? '...' : 'Логи' }}
                </button></div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <ol class="attempts-mobile-list">
        <li v-for="attempt in attempts" :key="attempt.run_id" class="attempts-mobile-row">
          <span class="arena-status-icon" :class="attemptPresentation(attempt).tone" aria-hidden="true">{{ attemptPresentation(attempt).icon }}</span>
          <div class="attempts-mobile-main">
            <strong v-if="canManage">{{ attempt.requested_by }}</strong>
            <time :datetime="attempt.finished_at || attempt.created_at">{{ formatTime(attempt.finished_at || attempt.created_at) }}</time>
            <span :class="attemptPresentation(attempt).tone === 'error' ? 'text-danger' : 'text-muted'">{{ attemptPresentation(attempt).label }}</span>
            <small v-if="canManage && attemptReason(attempt)" class="reason">{{ attemptReason(attempt) }}</small>
            <details v-if="canManage"><summary>Подробнее</summary>{{ attempt.run_id }}</details>
          </div>
          <div class="attempts-mobile-actions">
            <strong class="mono">{{ attemptScore(attempt) }}</strong>
            <RouterLink :to="attemptLink(attempt)" class="btn btn-sm btn-outline-secondary">Разобрать</RouterLink>
            <ActionMenu v-if="canManage" label="Действия попытки" :items="[{ id: 'logs', label: 'Логи', disabled: logsLoadingRunId === attempt.run_id }]" @select="showLogs(attempt.run_id)" />
          </div>
        </li>
      </ol>
      </template>

      <Teleport to="body">
      <div v-if="selectedLogs" class="attempts-log-overlay" @click.self="closeLogs">
      <section class="attempts-log-panel" role="dialog" aria-label="Логи попытки" v-dialog-focus="closeLogs">
        <div class="attempts-log-head mb-2">
          <div>
            <div class="fw-semibold">Логи попытки</div>
            <div v-if="selectedLogsRunId" class="small text-muted mono">{{ selectedLogsRunId }}</div>
          </div>
          <button class="btn btn-sm btn-outline-secondary" type="button" @click="closeLogs">Закрыть</button>
        </div>
        <pre class="mono small mb-0">{{ selectedLogs }}</pre>
      </section>
      </div>
      </Teleport>
    </article>
  </section>
</template>

<script setup lang="ts">
import ArenaTutor from '../components/ArenaTutor.vue';
import { attemptPresentation, attemptReason, formatTime } from '../lib/attemptPresentation';
import ActionMenu from '../components/ActionMenu.vue';
import LoadingSkeleton from '../components/LoadingSkeleton.vue';
import { computed, onMounted, ref } from 'vue';
import { RouterLink, useRoute, useRouter } from 'vue-router';

import RunReasonBadge from '../components/RunReasonBadge.vue';
import {
  getGame,
  getSingleTaskAttemptLogs,
  listSingleTaskAttempts,
  type GameDto,
  type RunDto,
} from '../lib/api';
import { useSessionStore } from '../stores/session';

const route = useRoute();
const router = useRouter();
function attemptLink(attempt: RunDto) {
  return { name: 'task-run', params: { gameId: attempt.game_id }, query: { inspect_run: attempt.run_id, back: route.fullPath, attempt_user: requestedBy.value || undefined, attempt_offset: offset.value || undefined } };
}
const sessionStore = useSessionStore();

const game = ref<GameDto | null>(null);
const isGameLoading = ref(false);
const gameError = ref('');

const attempts = ref<RunDto[]>([]);
const attemptsError = ref('');
const isLoading = ref(false);

const statusLabels: Record<RunDto['status'], string> = {
  created: 'Создан', queued: 'В очереди', running: 'Выполняется', finished: 'Завершён',
  failed: 'Ошибка запуска', timeout: 'Таймаут', canceled: 'Остановлен',
};
const filtersOpen = ref(false);
const hasNext = ref(false);
const appliedFilters = computed(() => {
  const { status, requested_by, limit } = route.query;
  return [
    statusLabels[status as RunDto['status']], requested_by, Number(limit) && Number(limit) !== 20 ? 'По ' + limit : '',
  ].filter(Boolean).join(' · ');
});
const requestedBy = ref(typeof route.query.requested_by === 'string' ? route.query.requested_by : '');
const statusFilter = ref<'' | 'created' | 'queued' | 'running' | 'finished' | 'failed' | 'timeout' | 'canceled'>(typeof route.query.status === 'string' && ['created','queued','running','finished','failed','timeout','canceled'].includes(route.query.status) ? route.query.status as RunDto['status'] : '');
const limit = ref(Math.min(100, Math.max(5, Number(route.query.limit) || 20)));
const offset = ref(Math.max(0, Number(route.query.offset) || 0));

const selectedLogs = ref('');
const selectedLogsRunId = ref('');
const logsLoadingRunId = ref('');

const normalizedLimit = computed(() => Math.max(5, Math.min(100, Math.trunc(Number(limit.value)) || 20)));
const canManage = computed(() => sessionStore.role === 'teacher' || sessionStore.role === 'admin');
const currentPage = computed(() => Math.floor(offset.value / normalizedLimit.value) + 1);

const solvedCount = computed(() => attempts.value.filter(attempt => attemptPresentation(attempt).tone === 'success').length);
const activeCount = computed(
  () => attempts.value.filter((attempt) => attempt.status === 'running' || attempt.status === 'queued').length
);
const bestScore = computed(() => {
  let best: number | null = null;
  for (const attempt of attempts.value) {
    const score = attemptScoreValue(attempt);
    if (score === null) continue;
    if (best === null || score > best) best = score;
  }
  return best;
});

function gameIdFromRoute(): string {
  return String(route.params.gameId || '').trim();
}

async function loadGame(): Promise<void> {
  const gameId = gameIdFromRoute();
  if (!gameId) {
    gameError.value = 'Не найдена задача для просмотра попыток';
    return;
  }
  isGameLoading.value = true;
  gameError.value = '';
  try {
    game.value = await getGame(gameId);
  } catch (error) {
    gameError.value = error instanceof Error ? error.message : 'Не удалось загрузить игру';
  } finally {
    isGameLoading.value = false;
  }
}

let requestNumber = 0;
async function loadAttempts(): Promise<void> {
  const ticket = ++requestNumber;
  const gameId = gameIdFromRoute();
  if (!gameId) return;
  limit.value = normalizedLimit.value;
  await router.replace({ query: { requested_by: requestedBy.value || undefined, status: statusFilter.value || undefined, limit: limit.value, offset: offset.value || undefined } });
  isLoading.value = true;
  attemptsError.value = '';
  selectedLogs.value = '';
  selectedLogsRunId.value = '';
  try {
    const pageSize = normalizedLimit.value;
    const rows = await listSingleTaskAttempts({
      game_id: gameId,
      requested_by: requestedBy.value || undefined,
      status: statusFilter.value || undefined,
      limit: pageSize + 1,
      offset: offset.value,
    });
    if (ticket !== requestNumber) return;
    attempts.value = rows.slice(0, pageSize);
    hasNext.value = rows.length > pageSize;
  } catch (error) {
    if (ticket !== requestNumber) return;
    attemptsError.value = error instanceof Error ? error.message : 'Не удалось загрузить попытки';
  } finally {
    if (ticket === requestNumber) isLoading.value = false;
  }
}

async function applyFilters(): Promise<void> {
  offset.value = 0;
  await loadAttempts();
}

async function resetFilters(): Promise<void> {
  requestedBy.value = '';
  statusFilter.value = '';
  limit.value = 20;
  offset.value = 0;
  await loadAttempts();
}

async function nextPage(): Promise<void> {
  offset.value += normalizedLimit.value;
  await loadAttempts();
}

async function prevPage(): Promise<void> {
  offset.value = Math.max(0, offset.value - normalizedLimit.value);
  await loadAttempts();
}

async function showLogs(runId: string): Promise<void> {
  logsLoadingRunId.value = runId;
  selectedLogs.value = '';
  selectedLogsRunId.value = runId;
  try {
    const logs = await getSingleTaskAttemptLogs(runId);
    selectedLogs.value = logs.lines.length > 0 ? logs.lines.join('\n') : 'Логи отсутствуют';
  } catch (error) {
    selectedLogs.value = error instanceof Error ? error.message : 'Не удалось получить логи';
  } finally {
    logsLoadingRunId.value = '';
  }
}

function closeLogs(): void {
  selectedLogs.value = '';
  selectedLogsRunId.value = '';
}

function attemptScoreValue(run: RunDto): number | null {
  const payload = run.result_payload;
  if (!payload || typeof payload !== 'object') return null;
  const metrics = payload.metrics;
  if (!metrics || typeof metrics !== 'object') return null;
  const source = metrics as Record<string, unknown>;
  return typeof source.score === 'number' ? source.score : null;
}

function attemptScore(run: RunDto): string {
  const value = attemptScoreValue(run);
  return value === null ? '—' : String(value);
}

onMounted(async () => {
  await loadGame();
  await loadAttempts();
});
</script>

<style scoped>
.attempts-page {
  gap: 0.9rem;
}

.attempts-hero {
  position: relative;
  overflow: hidden;
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  align-items: flex-start;
  background: var(--agp-surface);
  background-position: center, center, center, right 1rem center;
  background-repeat: no-repeat;
}

.attempts-hero::before {
  content: none;
}

.attempts-hero > * {
  position: relative;
}


.attempts-hero-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 0.5rem;
}

.attempts-filter-panel, .extra-filters, .desktop-limit {
  display: flex;
  gap: .75rem;
  align-items: end;
  flex-wrap: wrap;
}
.attempts-filter-panel > label { min-width: 13rem; }
.extra-filters label { flex: 1; }
.desktop-limit { align-items: center; }
.desktop-limit input { width: 5rem; }
.mobile-limit, .toggle-filters { display: none; }
.reason { max-width: 34rem; overflow-wrap: anywhere; color: var(--agp-text-muted); }
.attempts-table td { overflow-wrap: anywhere; }
.attempts-table details { max-width: 16rem; }
.attempts-log-head > div { min-width: 0; overflow-wrap: anywhere; }

.attempts-pager {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.attempts-table {
  --bs-table-bg: transparent;
  --bs-table-striped-bg: rgba(248, 250, 252, 0.78);
  border-color: var(--agp-border);
}

.attempts-table thead th {
  color: var(--agp-text-muted);
  font-size: 0.76rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.attempt-status {
  display: inline-flex;
  align-items: center;
  gap: .35rem;
  border-radius: 999px;
  padding: .2rem .55rem;
  font-size: .82rem;
  font-weight: 600;
  white-space: nowrap;
  color: var(--agp-text-muted);
  background: var(--agp-surface-soft);
}
.attempt-status--success { background: var(--arena-success-soft); color: var(--agp-success); }
.attempt-status--error { background: var(--arena-error-soft); color: var(--agp-danger); }

.attempts-log-panel {
  border: 1px solid var(--agp-border);
  background: var(--agp-surface);
  border-radius: 8px;
  padding: 0.85rem;
  width: min(620px, 100%);
  max-height: calc(100dvh - 32px);
  overflow-y: auto;
  color: var(--agp-text);
}
.attempts-log-overlay { position: fixed; inset: 0; z-index: 300; display: grid; place-items: center; padding: 16px; background: #10182766; }

.attempts-log-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 0.75rem;
}

.attempts-log-panel pre {
  max-height: 18rem;
  overflow: auto;
  white-space: pre-wrap;
}

@media (max-width: 767px) {
  .attempts-hero { flex-direction: column; gap: .6rem; }
  .attempts-hero-actions { width: 100%; }
  .attempts-hero-actions .btn { flex: 1; }
  .desktop-limit, .extra-filters { display: none; }
  .toggle-filters, .mobile-limit { display: block; }
  .attempts-filter-panel > label { flex: 1; min-width: 0; }
  .extra-filters.opened { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); width: 100%; }
  .extra-filters label:not(.mobile-limit) { grid-column: 1 / -1; }
  .extra-filters .mobile-limit { grid-column: 1 / -1; }
}
.attempts-summary { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 24px; font-size: 13px; color: var(--agp-text-muted); }
.attempts-summary strong { margin-left: 4px; color: var(--agp-text); font-variant-numeric: tabular-nums; font-weight: 500; }
.attempts-hero { padding-block: 0 8px; align-items: flex-start; background: transparent; }
.attempts-hero h1 { margin-bottom: 4px !important; }
.attempts-mobile-list { display: none; }
@media (max-width: 767px) {
  .attempts-desktop-list { display: none; }
  .attempts-mobile-list { display: grid; list-style: none; margin: 0; padding: 0; }
  .attempts-mobile-row { display: grid; grid-template-columns: 20px minmax(0, 1fr) auto; align-items: start; gap: 8px; padding: 12px 0; border-top: 1px solid var(--agp-border); }
  .attempts-mobile-main { display: grid; gap: 4px; min-width: 0; overflow-wrap: anywhere; font-size: 13px; }
  .attempts-mobile-main strong { font-weight: 500; }
  .attempts-mobile-main time { color: var(--agp-text-muted); font-size: 12px; }
  .attempts-mobile-actions { display: grid; grid-template-columns: auto auto; align-items: center; justify-content: end; gap: 4px 8px; }
  .attempts-mobile-actions strong { grid-column: 1 / -1; text-align: right; font-size: 13px; }
}
</style>
