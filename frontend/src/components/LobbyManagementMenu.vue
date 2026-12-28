<template>
  <button v-if="!compact && lobby.team_play" class="btn room-action" type="button" @click="select('copy')">
    Пригласить
  </button>
  <ActionMenu
    :label="compact ? 'Действия лобби «' + lobby.title + '»' : 'Действия лобби'"
    :compact="compact"
    :prefer-above="compact"
    :items="items"
    @toggle="menuOpen = $event"
    @select="select"
  />
  <LobbySettingsDialog v-if="dialog === 'settings'" :lobby="lobby" @saved="emit('saved', $event)" @close="dialog = null" />
  <LobbyDialog v-if="dialog === 'link'" title="Ссылка на лобби" @close="dialog = null">
    <input class="form-control" aria-label="Ссылка на лобби" :value="inviteUrl" readonly @focus="selectLink" />
    <p class="small text-muted mt-2 mb-0">Скопируйте ссылку и передайте её участникам.</p>
  </LobbyDialog>
  <LobbyDialog
    v-if="!locked && (dialog === 'stop' || dialog === 'delete')"
    :title="dialog === 'delete' ? 'Удалить лобби?' : 'Остановить тренировку?'"
    :busy="busy"
    @close="dialog = null"
  >
    <p v-if="dialog === 'delete'">
      Вы удалите лобби <strong>«{{ lobby.title }}»</strong> и все тренировочные матчи.
      <template v-if="lobby.team_play">Черновики участников тоже будут удалены.</template>
      Это действие нельзя отменить.
    </p>
    <p v-else>
      В лобби <strong>«{{ lobby.title }}»</strong> прервутся текущие тренировочные матчи и очистится очередь.
      Тренировку можно будет возобновить.
    </p>
    <footer class="d-flex flex-wrap justify-content-end gap-2">
      <button class="btn btn-outline-secondary" type="button" :disabled="busy" @click="dialog = null">Отмена</button>
      <button class="btn btn-danger" type="button" :disabled="busy" @click="confirm">
        {{ dialog === 'delete' ? 'Удалить лобби' : 'Остановить тренировку' }}
      </button>
    </footer>
  </LobbyDialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { listCompetitions, type LobbyDto } from '../lib/api';
import { lobbyCardActions, lobbyManagementActions, locksLobby, type LobbyDeletionState } from '../lib/lobbyActions';
import ActionMenu, { type ActionMenuItem } from './ActionMenu.vue';
import LobbyDialog from './LobbyDialog.vue';
import LobbySettingsDialog from './LobbySettingsDialog.vue';

const props = defineProps<{
  lobby: LobbyDto;
  tournamentActive?: boolean;
  compact?: boolean;
  busy: boolean;
  playerActions?: ActionMenuItem[];
}>();
const emit = defineEmits<{
  saved: [lobby: LobbyDto];
  copied: [];
  player: [action: string];
  status: [status: 'open' | 'stopped'];
  delete: [];
}>();
const router = useRouter();
const dialog = ref<'link' | 'settings' | 'stop' | 'delete' | null>(null);
const menuOpen = ref(false);
const deletion = ref<LobbyDeletionState>('checking');
const locked = computed(() => props.compact ? deletion.value !== 'allowed' : Boolean(props.tournamentActive));
const items = computed(() => props.compact
  ? lobbyCardActions(deletion.value, props.busy)
  : lobbyManagementActions(props.lobby, locked.value, props.busy, props.playerActions),
);
const inviteUrl = computed(() => new URL(
  router.resolve({ name: 'lobby', params: { lobbyId: props.lobby.lobby_id } }).href,
  window.location.origin,
).href);

// Paused training and a tournament look alike in the catalog. Only query the open card.
watch([menuOpen, () => props.lobby.status], async ([open, status], [, previousStatus], onCleanup) => {
  if (!props.compact) return;
  if (status !== previousStatus && dialog.value === 'delete') dialog.value = null;
  if (!open) return;
  let stale = false;
  onCleanup(() => { stale = true; });
  deletion.value = 'checking';
  try {
    const competitions = await listCompetitions({ lobby_id: props.lobby.lobby_id });
    if (!stale) deletion.value = competitions.some(locksLobby) ? 'locked' : 'allowed';
  } catch {
    if (!stale) deletion.value = 'error';
  }
});

watch(items, (actions) => {
  if (dialog.value && dialog.value !== 'link' && !actions.some((item) => item.id === dialog.value)) {
    dialog.value = null;
  }
});

function selectLink(event: FocusEvent) {
  (event.target as HTMLInputElement).select();
}

async function select(action: string) {
  if (action === 'copy') {
    try {
      await navigator.clipboard.writeText(inviteUrl.value);
      emit('copied');
    } catch {
      dialog.value = 'link';
    }
  } else if (action === 'resume') emit('status', 'open');
  else if (action === 'settings' || action === 'stop' || action === 'delete') dialog.value = action;
  else emit('player', action);
}

function confirm() {
  if (props.busy || locked.value) return;
  if (dialog.value === 'delete') emit('delete');
  if (dialog.value === 'stop') emit('status', 'stopped');
  dialog.value = null;
}
</script>
