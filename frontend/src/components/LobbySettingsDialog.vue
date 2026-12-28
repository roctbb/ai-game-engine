<template>
  <LobbyDialog title="Настройки лобби" :busy="saving" @close="emit('close')">
    <form class="settings" @submit.prevent="save">
      <fieldset>
        <legend>Вход</legend>
        <label class="wide">
          Название
          <input v-model.trim="title" class="form-control" required minlength="2" maxlength="120" />
        </label>
        <label>
          Доступ
          <select v-model="access" class="form-select">
            <option value="public">Открытое</option>
            <option value="code">По коду</option>
          </select>
        </label>
        <label>
          {{ lobby.team_play ? 'Лимит команд' : 'Лимит игроков' }}
          <input v-model.number="limit" class="form-control" type="number" required :min="minimum" max="512" />
        </label>
        <p v-if="limit < minimum || limit > 512 || !Number.isInteger(limit)" class="wide small text-danger mb-0" role="alert">
          Занято мест — {{ occupied }}. Укажите целое число от {{ minimum }} до 512.
        </p>
        <label v-if="access === 'code'" class="wide">
          Код входа
          <input v-model.trim="code" class="form-control" maxlength="120" :required="lobby.access !== 'code'"
            :placeholder="lobby.access === 'code' ? 'Оставить текущий код' : 'Введите код'" autocomplete="off" />
        </label>
      </fieldset>
      <fieldset v-if="available">
        <legend>Помощник</legend>
        <label class="wide">Нейрослав в тренировках
          <select v-model="tutor" class="form-select">
            <option value="off">Выключен</option>
            <option value="reference">Только правила игры, Python и API</option>
            <option value="debug">Только отладка</option>
            <option value="learn">Учебный режим · правила, отладка и свои идеи</option>
          </select>
        </label>
        <label v-if="tutor !== 'off'" class="wide">Модель Нейрослава
          <select v-model="tutorModel" class="form-select">
            <option value="default">По умолчанию в GeekClass</option>
            <option value="gpt-6.1-sol">GPT-6.1 Sol</option>
            <option value="gpt-6.1-terra">GPT-6.1 Terra</option>
          </select>
        </label>
      </fieldset>
      <p v-if="error" class="wide small text-danger mb-0" role="alert">{{ error }}</p>
      <footer class="wide d-flex justify-content-end flex-wrap gap-2 mt-1">
        <button class="btn btn-outline-secondary" type="button" :disabled="saving" @click="emit('close')">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="!canSave">{{ saving ? 'Сохраняем…' : available ? 'Сохранить вход и помощника' : 'Сохранить настройки входа' }}</button>
      </footer>
    </form>
    <details class="mt-3 pt-3">
      <summary>Честный режим · {{ lobby.fair_mode ? 'включён' : 'выключен' }}</summary>
      <LobbyFairModeSettings :lobby="lobby" @saved="emit('saved', $event)" />
    </details>
    <details v-if="available || turns.length" class="mt-3 pt-3">
      <summary>Журнал вопросов · {{ turns.length }}</summary>
      <p v-if="!turns.length" class="small mt-2">Участники пока не задавали вопросов.</p>
      <article v-for="turn in turns" :key="turn.created_at" class="small mt-3 text-break">
        <strong>{{ turn.name }} · {{ turn.character || turn.slot }} · {{ new Date(turn.created_at).toLocaleString('ru') }}</strong>
        <div v-if="turn.latency_ms != null" class="text-muted">
          {{ turn.model }} · {{ (turn.latency_ms / 1000).toFixed(1) }} с
          <span v-if="turn.cached"> · из кеша</span>
          <span v-if="turn.tokens != null"> · {{ turn.tokens }} токенов</span>
          <span v-if="turn.cost_usd != null"> · {{ turn.cost_usd.toFixed(5) }} USD</span>
        </div>
        <p v-if="turn.goal">Замысел · {{ turn.goal }}</p><p>{{ turn.question }}</p><p>{{ turn.answer }}</p><pre v-if="turn.example">{{ turn.example }}</pre>
      </article>
    </details>
  </LobbyDialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { request, updateLobby, type LobbyDto } from '../lib/api';
import LobbyDialog from './LobbyDialog.vue';
import LobbyFairModeSettings from './LobbyFairModeSettings.vue';

const props = defineProps<{ lobby: LobbyDto }>();
const emit = defineEmits<{ saved: [lobby: LobbyDto]; close: [] }>();
const initial = props.lobby;
const title = ref(initial.title);
const initialTutor = initial.tutor_mode ?? (initial.fair_mode ? 'off' : 'learn');
const tutor = ref(initialTutor);
const initialModel = initial.tutor_model ?? 'default';
const tutorModel = ref(initialModel);
interface Turn { latency_ms?: number; model?: string; cached?: boolean; tokens?: number; cost_usd?: number; goal?: string; name: string; created_at: string; slot: string; character: string | null; question: string; answer: string; example: string | null }
const available = ref(false);
const turns = ref<Turn[]>([]);
request<{ available: boolean; history: Turn[] }>('/lobbies/' + initial.lobby_id + '/tutor/history')
  .then(result => { available.value = result.available; turns.value = result.history.reverse(); })
  .catch(() => { error.value = 'Не удалось загрузить журнал помощника'; });
const access = ref(initial.access);
const limit = ref(initial.max_teams);
const code = ref('');
const saving = ref(false);
const error = ref('');
const occupied = computed(() => props.lobby.teams.filter((team) => !team.training_only).length);
const minimum = computed(() => Math.max(1, occupied.value));
const changes = computed(() => ({
  ...(tutor.value !== 'off' && tutorModel.value !== initialModel && { tutor_model: tutorModel.value }),
  ...(tutor.value !== initialTutor && { tutor_mode: tutor.value }),
  ...(title.value !== initial.title && { title: title.value }),
  ...(limit.value !== initial.max_teams && { max_teams: limit.value }),
  ...(access.value !== initial.access && { access: access.value }),
  ...(access.value === 'code' && code.value && { access_code: code.value }),
}));
const canSave = computed(() =>
  !saving.value && Object.keys(changes.value).length > 0 && title.value.length >= 2 &&
  Number.isInteger(limit.value) && limit.value >= minimum.value && limit.value <= 512 &&
  (access.value === 'public' || props.lobby.access === 'code' || Boolean(code.value)),
);

async function save() {
  if (!canSave.value) return;
  saving.value = true;
  error.value = '';
  try {
    const updated = await updateLobby({ lobby_id: initial.lobby_id, ...changes.value });
    emit('saved', updated);
    emit('close');
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : 'Не удалось сохранить настройки';
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.settings { display: grid; gap: .9rem; }
legend { font-size: 1rem; font-weight: 650; margin: 0 0 .45rem; }
fieldset + fieldset { border-top: 1px solid var(--agp-border); }
fieldset + fieldset legend { padding-top: .75rem; }
fieldset {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: .85rem;
}
.settings label { display: grid; gap: .3rem; font-size: .9rem; }
.wide { grid-column: 1 / -1; }
details { border-top: 1px solid var(--agp-border); font-size: .9rem; }
@media (max-width: 430px) {
  fieldset { grid-template-columns: minmax(0, 1fr); }
}
</style>
