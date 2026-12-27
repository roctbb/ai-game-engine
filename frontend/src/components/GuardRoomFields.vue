<template>
  <fieldset :disabled="disabled" class="d-grid gap-2">
    <label class="form-check"><input v-model="enabled" class="form-check-input" type="checkbox" />
      <span class="form-check-label">Честный режим · учебная сеть</span>
    </label>
    <p class="small text-muted mb-0">Вход и участие требуют авторизации устройства в сети exam. Преподаватель видит уведомления об отключениях.</p>
    <label v-if="enabled" class="d-grid gap-1">Кабинет Guard
      <select v-model="roomId" class="form-select" :disabled="loading" aria-label="Кабинет Guard">
        <option value="">Выберите кабинет</option>
        <option v-for="room in rooms" :key="room.id" :value="room.id">{{ room.name }}</option>
      </select>
    </label>
    <p v-if="error" class="small text-danger mb-0" role="alert">{{ error }} <button type="button" class="btn btn-link btn-sm" @click="loadRooms">Повторить</button></p>
  </fieldset>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue';
import { listGuardRooms } from '../lib/api';
defineProps<{ disabled?: boolean }>();
const enabled = defineModel<boolean>('enabled', { required: true });
const roomId = defineModel<string>('roomId', { required: true });
const rooms = ref<Array<{ id: string; name: string }>>([]);
const loading = ref(false);
const error = ref('');
async function loadRooms() {
  loading.value = true; error.value = '';
  try { rooms.value = (await listGuardRooms()).items; }
  catch (failure) { error.value = failure instanceof Error ? failure.message : 'Не удалось загрузить кабинеты'; }
  finally { loading.value = false; }
}
watch(enabled, value => { if (value) void loadRooms(); }, { immediate: true });
</script>
