<template>
  <LobbyDialog :title="practice ? 'Проверить с ботами' : 'Дуэль с ботами'" :busy="busy" @close="emit('close')">
    <p v-if="practice && hero" class="mb-1"><strong>{{ hero }} · черновик</strong></p>
    <p v-if="!practice">За команду сыграют опубликованные программы.</p>
    <p v-else-if="training">За команду сыграют черновики. Для пустых мест возьмём стартовые шаблоны.</p>
    <p v-else>Проверяем открытый черновик. Остальные места займут боты. Сложность влияет только на соперников.</p>
    <form @submit.prevent="emit('start', level)">
      <fieldset v-if="options.length > 1" :disabled="busy">
        <legend class="fs-6 fw-bold">Сложность соперников</legend>
        <label v-for="option in options" :key="option.value" class="level" :class="{ selected: level === option.value }">
          <input v-model="level" type="radio" name="difficulty" :value="option.value" />
          <span>
            <strong>{{ option.label }}</strong>
            <small v-if="option.description" class="d-block text-muted">{{ option.description }}</small>
          </span>
        </label>
      </fieldset>
      <p class="small text-muted mt-2">Матч не влияет на статистику лобби.</p>
      <p v-if="error" role="alert" class="small text-danger">{{ error }}</p>
      <footer class="d-flex justify-content-end gap-2">
        <button type="button" class="btn btn-outline-secondary" :disabled="busy" @click="emit('close')">Отмена</button>
        <button class="btn btn-primary" :disabled="busy">{{ busy ? 'Запускаем…' : practice ? 'Начать пробу' : 'Начать дуэль' }}</button>
      </footer>
    </form>
  </LobbyDialog>
</template>

<script setup lang="ts">
import { gameProfile } from '../lib/gameProfile';
import { ref } from 'vue';
import type { BotDifficulty } from '../lib/api';
import LobbyDialog from './LobbyDialog.vue';

const props = defineProps<{ game: string; hero?: string; practice: boolean; training?: boolean; busy: boolean; error: string }>();
const emit = defineEmits<{ close: []; start: [level: BotDifficulty] }>();
const profile = gameProfile(props.game);
const labels = { easy: 'Простые', medium: 'Средние', hard: 'Сложные' };
const options = (profile.botLevels ?? ['hard']).map(value => ({
  value, label: labels[value], description: profile.botDescriptions?.[value],
}));
const level = ref<BotDifficulty>(options.find(o => o.value === 'medium')?.value ?? options[0].value);
</script>

<style scoped>
.level {
  display: flex;
  align-items: baseline;
  gap: .75rem;
  padding: .7rem .85rem;
  border: 1px solid var(--agp-border);
  border-radius: .65rem;
  cursor: pointer;
}
.level + .level { margin-top: .5rem; }
.selected { border-color: var(--agp-primary); background: var(--agp-primary-soft); }
</style>
