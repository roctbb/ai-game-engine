import { computed, ref, watch, type Ref } from 'vue';
import { listEligibleCompetitionTeams, type LobbyDto } from './api';

export function useCompetitionRoster(lobby: Ref<Pick<LobbyDto, 'lobby_id' | 'teams'> | null>, open: Ref<boolean>) {
  const mode = ref<'queue' | 'selected'>('queue');
  const selectedIds = ref<string[]>([]);
  const eligibleIds = ref<Set<string> | null>(null);
  const loadFailed = ref(false);

  watch(() => open.value ? lobby.value?.lobby_id : null, (lobbyId, _, onCleanup) => {
    eligibleIds.value = null;
    loadFailed.value = false;
    if (!lobbyId) return;

    // Code can change without a new lobby snapshot.
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh(id: string) {
      try {
        const ids = await listEligibleCompetitionTeams(id);
        if (closed) return;
        eligibleIds.value = new Set(ids);
        loadFailed.value = false;
      } catch {
        if (closed) return;
        eligibleIds.value = null;
        loadFailed.value = true;
      }
      timer = setTimeout(() => refresh(id), 5000);
    }
    onCleanup(() => {
      closed = true;
      clearTimeout(timer);
    });
    void refresh(lobbyId);
  }, { immediate: true });

  const players = computed(() => lobby.value?.teams.filter(team => eligibleIds.value?.has(team.team_id)) ?? []);
  const queuedCount = computed(() => players.value.filter(team => team.ready).length);
  watch(players, current => {
    if (!eligibleIds.value) return;
    const available = new Set(current.map(team => team.team_id));
    selectedIds.value = selectedIds.value.filter(id => available.has(id));
  });
  const count = computed(() => {
    if (!eligibleIds.value) return 0;
    return mode.value === 'queue' ? queuedCount.value : selectedIds.value.length;
  });
  const loading = computed(() => !eligibleIds.value && !loadFailed.value);
  return { mode, selectedIds, players, queuedCount, count, loading, loadFailed };
}
