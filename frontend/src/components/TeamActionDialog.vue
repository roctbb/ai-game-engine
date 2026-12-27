<template>
  <TeamCrestPicker
    v-if="action === 'crest'"
    dialog-only
    :value="team.crest"
    :teams="teams"
    :own-id="team.id"
    :disabled="busy"
    @select="submit({ crest: $event })"
    @close="emit('close')"
  />
  <LobbyDialog
    v-else
    :title="renaming ? 'Переименовать команду' : team.bot ? 'Убрать бота?' : 'Распустить команду?'"
    :busy="busy"
    @close="emit('close')"
  >
    <form @submit.prevent="submit(renaming ? { name } : {})">
      <template v-if="renaming">
        <label class="form-label w-100">
          Новое название команды
          <input v-model="input" class="form-control mt-1" maxlength="48" required />
        </label>
        <p v-if="duplicate" class="small text-danger" role="alert">Это название уже занято.</p>
      </template>
      <p v-else-if="team.bot">«{{ team.name }}» больше не будет участвовать в тренировках этого лобби.</p>
      <p v-else>
        Команда <strong>«{{ team.name }}»</strong> исчезнет из лобби.
        Участники вернутся в список «Без команды». Личные черновики сохранятся.
      </p>
      <footer class="d-flex flex-wrap justify-content-end gap-2 mt-3">
        <button type="button" class="btn btn-outline-secondary" :disabled="busy" @click="emit('close')">Отмена</button>
        <button type="submit" class="btn" :class="renaming ? 'btn-primary' : 'btn-danger'" :disabled="!canSubmit">
          {{ renaming ? 'Переименовать' : team.bot ? 'Убрать бота' : 'Распустить команду' }}
        </button>
      </footer>
    </form>
  </LobbyDialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import type { Team } from '../lib/teamLobby';
import TeamCrestPicker from './TeamCrestPicker.vue';
import LobbyDialog from './LobbyDialog.vue';

const props = defineProps<{
  action: 'rename' | 'crest' | 'disband';
  team: Team;
  teams: Team[];
  busy: boolean;
}>();
const emit = defineEmits<{ close: []; apply: [action: string, extra: object] }>();
const input = ref(props.team.name);
const renaming = computed(() => props.action === 'rename');
const name = computed(() => input.value.trim().replace(/\s+/g, ' '));
const duplicate = computed(() => props.teams.some(
  (t) => t.id !== props.team.id && t.name.toLowerCase() === name.value.toLowerCase(),
));
const canSubmit = computed(() => !props.busy && (
  !renaming.value || (name.value && name.value !== props.team.name && !duplicate.value)
));

function submit(extra: object) {
  if (!canSubmit.value) return;
  emit('apply', props.action, { team_id: props.team.id, ...extra });
  emit('close');
}
</script>
