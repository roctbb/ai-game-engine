<template>
  <section class="agp-card p-3 d-grid gap-2" aria-label="Учебная сеть">
    <strong>Честный режим · {{ lobby.guard_room_name || 'учебная сеть' }}</strong>
    <span v-if="error" class="text-warning" role="status">{{ error }}</span>
    <div v-for="event in unread" :key="event.id" class="alert alert-danger mb-0" role="alert">
      <strong>{{ event.user_id }}</strong> отключился от учебной сети · {{ formatTime(event.occurred_at) }}
      <button class="btn btn-outline-danger btn-sm ms-2" @click="acknowledge(event.id)">Прочитано</button>
    </div>
    <div class="d-flex flex-wrap gap-3 small">
      <span v-for="player in presence?.participants || []" :key="player.user_id">
        {{ player.user_id }}: <strong :class="player.state === 'online' ? 'text-success' : 'text-warning'">{{ stateLabel(player.state) }}</strong>
      </span>
    </div>
    <details v-if="presence?.events.length"><summary class="small">История отключений ({{ presence.events.length }})</summary>
      <div v-for="event in presence.events.slice().reverse()" :key="event.id" class="small">{{ event.user_id }} · {{ formatTime(event.occurred_at) }}</div>
    </details>
  </section>
</template>
<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { acknowledgeGuardEvent, getLobbyGuardPresence, type GuardPresenceDto, type LobbyDto } from '../lib/api';
import { formatTime } from '../lib/attemptPresentation';
const props = defineProps<{ lobby: LobbyDto }>();
const presence = ref<GuardPresenceDto | null>(null), error = ref('');
const unread = computed(() => presence.value?.events.filter(event => !event.acknowledged) || []);
let timer: ReturnType<typeof setTimeout> | null = null;
let stopped = false;
function stateLabel(state: string) {
  return ({ online: 'в сети', offline: 'отключён', unbound: 'нужен повторный вход', unknown: 'сеть не подтверждена' } as Record<string, string>)[state] || 'сеть не подтверждена';
}
async function refresh() {
  try { presence.value = await getLobbyGuardPresence(props.lobby.lobby_id); error.value = ''; }
  catch { error.value = 'Не удалось обновить состояние учебной сети'; }
  if (!stopped) timer = setTimeout(refresh, 3000);
}
async function acknowledge(id: string) {
  try {
    await acknowledgeGuardEvent(props.lobby.lobby_id, id);
    const event = presence.value?.events.find(item => item.id === id);
    if (event) event.acknowledged = true;
  } catch { error.value = 'Не удалось отметить уведомление прочитанным'; }
}
onMounted(refresh);
onUnmounted(() => { stopped = true; if (timer) clearTimeout(timer); });
</script>
