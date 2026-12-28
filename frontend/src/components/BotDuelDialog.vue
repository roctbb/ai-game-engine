<template>
  <LobbyDialog :title="practice ? 'Проверить с ботами' : 'Дуэль с ботами'" :busy="busy" @close="emit('close')">
    <p v-if="practice && hero" class="mb-1"><strong>{{ hero }} · черновик</strong></p>
    <p v-if="!practice">За вашу команду сыграют три опубликованные программы.</p>
    <p v-else-if="training">За вашу команду сыграют три черновика. Для пустых мест возьмём стартовые шаблоны.</p>
    <p v-else>В матче участвуют ваш открытый черновик и два союзника-бота. Сложность меняет только стратегию соперников.</p>
    <form @submit.prevent="emit('start', level)">
      <fieldset :disabled="busy">
        <legend class="fs-6 fw-bold">Сложность соперников</legend>
        <label v-for="option in options" :key="option.value" class="level" :class="{ selected: level === option.value }">
          <input v-model="level" type="radio" name="difficulty" :value="option.value" />
          <span>
            <strong>{{ option.label }}</strong>
            <small class="d-block text-muted">{{ game === 'sleigh_chase_v1' ? option.sleigh : option.forest }}</small>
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
import { ref } from 'vue';
import type { BotDifficulty } from '../lib/api';
import LobbyDialog from './LobbyDialog.vue';

defineProps<{ game: string; hero?: string; practice: boolean; training?: boolean; busy: boolean; error: string }>();
const emit = defineEmits<{ close: []; start: [level: BotDifficulty] }>();
const level = ref<BotDifficulty>('medium');
const options = [
  {
    value: 'easy', label: 'Простые',
    forest: 'Идут прямо к ближайшему подарку. Гринч стреляет только в упор.',
    sleigh: 'Эльф ждёт, пока подарок упадёт. Гринч охраняет центр.',
  },
  {
    value: 'medium', label: 'Средние',
    forest: 'Ищут обход препятствий и несут домой по одному подарку. Гринч преследует соперников.',
    sleigh: 'Эльф заранее выходит к саням. Гринч целится в курьера и выбитые подарки.',
  },
  {
    value: 'hard', label: 'Сложные',
    forest: 'Собирают несколько подарков за рейс, расчищают путь и ставят сугробы у чужой базы.',
    sleigh: 'Эльф уклоняется от бросков, снеговик сопровождает его, а Гринч учитывает укрытия.',
  },
] as const;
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
