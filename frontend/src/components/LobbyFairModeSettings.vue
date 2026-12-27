<template>
  <section class="d-grid gap-2 my-3" aria-label="Честный режим">
    <GuardRoomFields v-model:enabled="enabled" v-model:room-id="roomId" :disabled="locked || saving" />
    <p v-if="locked" class="small text-muted mb-0">Условия входа можно изменить в пустом лобби до начала игр или после остановки.</p>
    <p v-if="error" class="text-danger small" role="alert">{{ error }}</p>
    <button class="btn btn-outline-primary" :disabled="locked || saving || (enabled && !roomId)" @click="save">{{ saving ? 'Сохраняем…' : 'Сохранить честный режим' }}</button>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import GuardRoomFields from './GuardRoomFields.vue';
import { configureLobbyGuard, type LobbyDto } from '../lib/api';
const props = defineProps<{ lobby: LobbyDto }>();
const emit = defineEmits<{ saved: [lobby: LobbyDto] }>();
const enabled = ref(false), roomId = ref(''), saving = ref(false), error = ref('');
const locked = computed(() => props.lobby.teams.length > 0 || !['draft', 'open', 'stopped'].includes(props.lobby.status));
watch(() => [props.lobby.lobby_id, props.lobby.fair_mode, props.lobby.guard_room_id], () => {
  enabled.value = Boolean(props.lobby.fair_mode); roomId.value = props.lobby.guard_room_id || '';
}, { immediate: true });
async function save() {
  saving.value = true; error.value = '';
  try { emit('saved', await configureLobbyGuard(props.lobby.lobby_id, enabled.value, enabled.value ? roomId.value : null)); }
  catch (failure) { error.value = failure instanceof Error ? failure.message : 'Не удалось сохранить режим'; }
  finally { saving.value = false; }
}
</script>
