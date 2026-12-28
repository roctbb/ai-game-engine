<template>
  <fieldset :disabled="disabled" class="d-grid gap-2">
    <label class="form-check mb-0">
      <input v-model="enabled" class="form-check-input" type="checkbox" :disabled="needsLogin && !enabled" />
      <span class="form-check-label">Честный режим · учебная сеть</span>
    </label>
    <div v-if="needsLogin" class="small text-muted">
      Нужен вход через GeekClass.
      <button v-if="session.options?.geekclass_enabled" type="button" class="btn btn-link btn-sm p-0" @click="signIn">
        {{ saveDraft ? 'Сохранить черновик и войти' : 'Войти через GeekClass' }}
      </button>
      <span v-else>Вход через GeekClass на этом сервере отключён.</span>
    </div>
    <template v-else-if="enabled">
      <p class="small text-muted mb-0">Участники авторизуют устройство в сети exam. Преподаватель видит уведомления об отключениях.</p>
      <label class="d-grid gap-1">Кабинет Guard
        <select v-model="roomId" class="form-select" :disabled="loading" aria-label="Кабинет Guard">
          <option value="">{{ loading ? 'Загрузка…' : 'Выберите кабинет' }}</option>
          <option v-for="room in rooms" :key="room.id" :value="room.id">{{ room.name }}</option>
        </select>
      </label>
      <p v-if="error" class="small text-danger mb-0" role="alert">
        {{ error }} <button v-if="retryable" type="button" class="btn btn-link btn-sm p-0" @click="loadRooms">Повторить</button>
      </p>
      <span v-else-if="!loading && !rooms.length" class="small text-muted">В этой учётной записи нет доступных кабинетов.</span>
    </template>
    <details v-if="!enabled" class="small text-muted">
      <summary>Как работает Guard</summary>
      Для участия нужно авторизовать устройство в сети exam. Преподаватель видит уведомления об отключениях.
    </details>
  </fieldset>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ApiError, listGuardRooms } from '../lib/api';
import { useSessionStore } from '../stores/session';

const props = defineProps<{ disabled?: boolean; saveDraft?: () => boolean }>();
const enabled = defineModel<boolean>('enabled', { required: true });
const roomId = defineModel<string>('roomId', { required: true });
const session = useSessionStore();
const route = useRoute();
const rooms = ref<Array<{ id: string; name: string }>>([]);
const loading = ref(false);
const error = ref('');
const retryable = ref(false);
const authorizationRequired = ref(false);
const needsLogin = computed(() => session.provider !== 'geekclass' || authorizationRequired.value);

function signIn() {
  if (props.saveDraft && !props.saveDraft()) return;
  const next = props.saveDraft ? '/lobbies/new?resume=guard' : route.fullPath;
  window.location.assign('/api/v1/auth/login?next=' + encodeURIComponent(next));
}

async function loadRooms() {
  if (loading.value || needsLogin.value) return;
  loading.value = true;
  error.value = '';
  try {
    rooms.value = (await listGuardRooms()).items;
    if (!rooms.value.some(room => room.id === roomId.value)) roomId.value = '';
  } catch (failure) {
    authorizationRequired.value = failure instanceof ApiError && failure.code === 'guard_authorization_required';
    error.value = failure instanceof ApiError ? failure.details : 'Не удалось загрузить кабинеты.';
    retryable.value = !authorizationRequired.value && !error.value.includes('не настроен');
  } finally { loading.value = false; }
}
watch(enabled, value => { if (value) void loadRooms(); }, { immediate: true });
</script>
