<template>
  <section class="agp-grid lobbies-page-simple">
    <header class="agp-page-heading lobbies-simple-head">
      <div class="d-flex flex-column flex-lg-row justify-content-between align-items-start gap-3">
        <div>
          <h1 class="h3 mb-0">{{ canManage ? 'Все лобби' : 'Доступные лобби' }}</h1>
        </div>
        <div class="lobbies-controls">
          <div class="lobbies-filter-wrap">
            <label class="visually-hidden" for="lobby-game-filter">Игра</label>
            <select id="lobby-game-filter" v-model="selectedGameId" class="form-select">
              <option value="">Все игры</option>
              <option v-for="game in lobbyGames" :key="game.game_id" :value="game.game_id">
                {{ game.title }}
              </option>
            </select>
          </div>
          <div class="btn-group" role="group" aria-label="Вид лобби">
            <button type="button" class="btn" :class="listView ? 'btn-outline-secondary' : 'btn-primary'"
              :aria-pressed="!listView" @click="setListView(false)">Карточки</button>
            <button type="button" class="btn" :class="listView ? 'btn-primary' : 'btn-outline-secondary'"
              :aria-pressed="listView" @click="setListView(true)">Список</button>
          </div>
          <RouterLink
            v-if="canManage"
            class="btn btn-primary lobbies-create-btn"
            :to="createLobbyRoute"
          >
            Создать лобби
          </RouterLink>
        </div>
      </div>

      <div v-if="selectedGameId" class="lobbies-active-filter mt-2">
        <span>Фильтр:</span>
        <strong>{{ selectedGameTitle }}</strong>
        <button class="btn btn-sm btn-link p-0" type="button" @click="selectedGameId = ''">сбросить</button>
      </div>
    </header>

    <article v-if="errorMessage" class="agp-card p-3 text-danger" role="alert">{{ errorMessage }}</article>

    <section class="lobbies-card-grid" :class="{ 'is-list': listView, 'is-staff': canManage }">
      <LoadingSkeleton v-if="isLoading && lobbies.length === 0" class="lobbies-empty-card" :count="4" label="Загрузка лобби…" />
      <article v-else-if="filteredLobbies.length === 0" class="agp-card p-4">
        <div class="agp-empty-state">
          <div>
            <h2 class="h6 mb-1">{{ selectedGameId ? 'Лобби по выбранной игре не найдены' : 'Лобби пока нет' }}</h2>
            <p class="small mb-0">
              <template v-if="selectedGameId">Смените игру в фильтре или выберите «Все игры».</template>
              <template v-else-if="canManage">Создайте лобби, чтобы пригласить участников.</template>
              <template v-else>Когда преподаватель откроет лобби, оно появится здесь.</template>
            </p>
          </div>
        </div>
      </article>

      <article
        v-for="lobby in filteredLobbies"
        :key="lobby.lobby_id"
        class="agp-card agp-lobby-card lobby-card-simple"
        :class="`lobby-card-simple--${lobby.status}`"
        :aria-busy="busyLobbyId === lobby.lobby_id"
      >
        <GameArtwork :slug="gamesById.get(lobby.game_id)?.slug" />
        <div class="lobby-card-content p-3">
          <div class="lobby-main">
            <div class="lobby-card-tools d-flex align-items-center gap-2 mb-2">
              <div class="d-flex gap-2 flex-wrap">
                <span v-if="canManage && busyLobbyId === lobby.lobby_id" class="agp-pill agp-pill--neutral">Удаляем…</span>
                <span v-else class="agp-pill" :class="statusPillClass(lobby.status)">{{ statusLabel(lobby.status) }}</span>
                <span v-if="lobby.access === 'code'" class="agp-pill agp-pill--neutral">по коду</span>
              </div>
              <LobbyManagementMenu
                v-if="canManage"
                compact
                :lobby="lobby"
                :busy="Boolean(busyLobbyId)"
                @saved="updateCard"
                @delete="removeCard(lobby)"
              />
            </div>
            <h2 class="h5 mb-1">
              <RouterLink
                v-if="canManage && busyLobbyId !== lobby.lobby_id"
                class="lobby-card-target lobby-card-link"
                :to="{ name: 'lobby', params: { lobbyId: lobby.lobby_id } }"
              >{{ lobby.title }}</RouterLink>
              <template v-else>{{ lobby.title }}</template>
            </h2>
            <p class="small text-muted mb-0 lobby-game">{{ gameTitle(lobby.game_id) }}</p>
            <div v-if="canManage || !needsLobbyCode(lobby)" class="small text-muted mt-2 lobby-presence">Онлайн {{ lobby.teams.filter(t => t.online).length }} · в очереди {{ lobby.teams.filter(t => t.ready).length }}</div>
            <p v-if="cardError?.id === lobby.lobby_id" class="small text-danger mt-2 mb-0" role="alert">{{ cardError.message }}</p>
            <div v-if="canManage || !needsLobbyCode(lobby)" class="lobby-card-meter mt-auto pt-3">
              <div>
                <span>{{ lobby.team_play ? 'Команды' : 'Игроки' }}</span>
                <strong class="mono">{{ lobbyPlayersLabel(lobby) }}</strong>
              </div>
              <i :style="{ width: `${lobbyOccupancyPercent(lobby)}%` }"></i>
            </div>
          </div>
          <div v-if="!canManage" class="agp-lobby-actions lobby-actions-simple">
            <button
              class="btn btn-primary lobby-card-target"
              type="button"
              :aria-label="enterButtonText(lobby) + ' · ' + lobby.title"
              :disabled="!canEnterLobby(lobby) || Boolean(busyLobbyId)"
              @click="enterLobby(lobby)"
            >
              {{ enterButtonText(lobby) }}
            </button>
          </div>
        </div>
      </article>
    </section>
  </section>
</template>

<script setup lang="ts">
import GameArtwork from '../components/GameArtwork.vue';
import LobbyManagementMenu from '../components/LobbyManagementMenu.vue';
import { statusPillClass } from '../lib/statusTone';
import LoadingSkeleton from '../components/LoadingSkeleton.vue';
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { RouterLink, useRoute, useRouter } from 'vue-router';

import {
  ApiError,
  deleteLobby,
  joinLobbyAsUser,
  listGames,
  listLobbies,
  type GameDto,
  type LobbyDto,
  type LobbyStatus,
  type StreamEnvelopeDto,
} from '../lib/api';
import { createResilientSSE } from '../lib/resilientSSE';
import { canListLobby, canManageLobbies, needsLobbyCode, studentLobbyAction } from '../lib/roleNavigation';
import { useSessionStore } from '../stores/session';

const router = useRouter();
const route = useRoute();
const sessionStore = useSessionStore();

const compact = window.matchMedia('(max-width: 760px)');
const listView = ref(false);
function viewKey() { return compact.matches ? 'lobby-view-mobile' : 'lobby-view'; }
function loadView() {
  let saved: string | null = null;
  try { saved = localStorage.getItem(viewKey()); } catch { /* Optional display preference. */ }
  listView.value = saved ? saved === 'list' : compact.matches;
}
function setListView(list: boolean) {
  listView.value = list;
  try { localStorage.setItem(viewKey(), list ? 'list' : 'cards'); } catch { /* In-memory only. */ }
}
loadView();
onMounted(() => compact.addEventListener('change', loadView));
onUnmounted(() => compact.removeEventListener('change', loadView));

const isLoading = ref(false);
const busyLobbyId = ref('');
const cardError = ref<{ id: string; message: string } | null>(null);
const errorMessage = ref('');
const games = ref<GameDto[]>([]);
const lobbies = ref<LobbyDto[]>([]);
const selectedGameId = ref(typeof route.query.game_id === 'string' ? route.query.game_id : '');
watch(selectedGameId, (gameId) => { void router.replace({ query: { ...route.query, game_id: gameId || undefined } }); });
watch(() => route.query.game_id, (gameId) => { selectedGameId.value = typeof gameId === 'string' ? gameId : ''; });
let lobbiesEventSource: ReturnType<typeof createResilientSSE> | null = null;
let lobbiesPollingHandle: ReturnType<typeof setInterval> | null = null;

const canManage = computed(() => canManageLobbies(sessionStore.role));
const lobbyGames = computed(() =>
  games.value
    .filter((game) => isLobbyCatalogGame(game))
    .slice()
    .sort((a, b) => a.title.localeCompare(b.title))
);
const createLobbyRoute = computed(() =>
  selectedGameId.value
    ? { name: 'lobby-create', query: { game_id: selectedGameId.value } }
    : { name: 'lobby-create' }
);
const filteredLobbies = computed(() => {
  const weight: Record<LobbyStatus, number> = {
    open: 0,
    draft: 1,
    running: 2,
    paused: 3,
    stopped: 4,
    updating: 5,
    closed: 6,
  };
  return lobbies.value
    .filter((lobby) => canListLobby(sessionStore.role, lobby))
    .filter((lobby) => !selectedGameId.value || lobby.game_id === selectedGameId.value)
    .sort((a, b) => {
      const returning = (item: LobbyDto) => !canManage.value && studentLobbyAction(item) === 'return';
      return Number(returning(b)) - Number(returning(a)) ||
        weight[a.status] - weight[b.status] || a.title.localeCompare(b.title, 'ru');
    });
});
const selectedGameTitle = computed(() => selectedGameId.value ? gameTitle(selectedGameId.value) : '');

function statusLabel(status: LobbyStatus): string {
  const labels: Record<LobbyStatus, string> = {
    draft: 'готовится',
    open: 'открыто',
    running: 'игра идет',
    paused: 'тренировка на паузе',
    stopped: 'остановлено',
    updating: 'обновляется',
    closed: 'закрыто',
  };
  return labels[status];
}

const gamesById = computed(() => new Map(games.value.map(game => [game.game_id, game])));

function gameTitle(gameId: string): string {
  return gamesById.value.get(gameId)?.title ?? gameId;
}

function isLobbyCatalogGame(game: GameDto): boolean {
  return game.mode !== 'single_task';
}

function canEnterLobby(lobby: LobbyDto): boolean {
  const action = studentLobbyAction(lobby);
  return action !== 'unavailable' && action !== 'full';
}

const entryLabels = {
  code: 'Войти по коду',
  join: 'Войти',
  return: 'Вернуться',
  watch: 'Смотреть',
  unavailable: 'Вход недоступен',
  full: 'Нет мест',
};

function enterButtonText(lobby: LobbyDto): string {
  if (busyLobbyId.value === lobby.lobby_id) return 'Входим…';
  return entryLabels[studentLobbyAction(lobby)];
}

function lobbyPlayersLabel(lobby: LobbyDto): string {
  return `${lobby.teams.filter(t => !t.training_only).length} / ${lobby.max_teams}`;
}

function lobbyOccupancyPercent(lobby: LobbyDto): number {
  if (!lobby.max_teams) return 0;
  return Math.max(0, Math.min(100, Math.round((lobby.teams.filter(t => !t.training_only).length / lobby.max_teams) * 100)));
}

function updateCard(updated: LobbyDto): void {
  cardError.value = null;
  lobbies.value = lobbies.value.map((lobby) => lobby.lobby_id === updated.lobby_id ? updated : lobby);
}

async function removeCard(lobby: LobbyDto): Promise<void> {
  if (!canManage.value || busyLobbyId.value) return;
  busyLobbyId.value = lobby.lobby_id;
  cardError.value = null;
  try {
    await deleteLobby(lobby.lobby_id);
    lobbies.value = lobbies.value.filter((item) => item.lobby_id !== lobby.lobby_id);
  } catch (error) {
    cardError.value = {
      id: lobby.lobby_id,
      message: error instanceof ApiError ? error.details : 'Не удалось удалить лобби. Проверьте соединение и повторите попытку.',
    };
  } finally {
    busyLobbyId.value = '';
  }
}

async function enterLobby(lobby: LobbyDto): Promise<void> {
  if (busyLobbyId.value || !canEnterLobby(lobby)) return;
  busyLobbyId.value = lobby.lobby_id;
  cardError.value = null;
  try {
    if (studentLobbyAction(lobby) === 'join') {
      await joinLobbyAsUser({ lobby_id: lobby.lobby_id });
    }
    await router.push({
      name: 'lobby', params: { lobbyId: lobby.lobby_id },
      state: {
        listedLobby: lobby.lobby_id, listedTitle: lobby.title,
        listedGame: gamesById.value.get(lobby.game_id)?.slug ?? '',
      },
    });
  } catch (error) {
    cardError.value = {
      id: lobby.lobby_id,
      message: error instanceof ApiError ? error.details : 'Не удалось войти в лобби. Повторите попытку.',
    };
  } finally {
    busyLobbyId.value = '';
  }
}

async function loadData(): Promise<void> {
  isLoading.value = true;
  errorMessage.value = '';
  try {
    const [fetchedGames, fetchedLobbies] = await Promise.all([listGames(), listLobbies()]);
    games.value = fetchedGames;
    lobbies.value = fetchedLobbies;

    if (selectedGameId.value && !lobbyGames.value.some((game) => game.game_id === selectedGameId.value)) {
      selectedGameId.value = '';
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : 'Не удалось загрузить лобби';
  } finally {
    isLoading.value = false;
  }
}

function startLobbiesLiveUpdates(): void {
  stopLobbiesLiveUpdates();
  if (typeof EventSource === 'undefined') {
    startLobbiesPolling();
    return;
  }

  lobbiesEventSource = createResilientSSE({
    url: `/api/v1/lobbies/stream?poll_interval_ms=1000&session_id=${encodeURIComponent(sessionStore.sessionId)}`,
    onOpen(source) {
      source.addEventListener('agp.update', (event: MessageEvent) => {
        try {
          const envelope = JSON.parse(event.data) as StreamEnvelopeDto<{ items?: LobbyDto[] }>;
          if (envelope.channel !== 'lobbies') return;
          const items = envelope.payload?.items;
          if (!Array.isArray(items)) return;
          lobbies.value = items;
        } catch {
          // Ignore malformed stream payload; the next snapshot will repair state.
        }
      });
    },
    onFallbackToPolling() {
      startLobbiesPolling();
    },
  });
}

function startLobbiesPolling(): void {
  stopLobbiesPolling();
  lobbiesPollingHandle = setInterval(async () => {
    if (document.hidden) return;
    try {
      const previous = lobbies.value;
      const snapshot = await listLobbies();
      // Do not overwrite a save or deletion completed while this request was in flight.
      if (previous === lobbies.value) lobbies.value = snapshot;
    } catch {
      // Keep last valid snapshot; next tick may succeed.
    }
  }, 5000);
}

function stopLobbiesPolling(): void {
  if (!lobbiesPollingHandle) return;
  clearInterval(lobbiesPollingHandle);
  lobbiesPollingHandle = null;
}

function stopLobbiesEventStream(): void {
  if (!lobbiesEventSource) return;
  lobbiesEventSource.close();
  lobbiesEventSource = null;
}

function stopLobbiesLiveUpdates(): void {
  stopLobbiesEventStream();
  stopLobbiesPolling();
}

onMounted(async () => {
  await loadData();
  startLobbiesLiveUpdates();
});

onUnmounted(() => {
  stopLobbiesLiveUpdates();
});
</script>
