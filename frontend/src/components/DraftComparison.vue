<template>
  <LobbyDialog title="Две версии черновика" wide :busy="busy" @close="emit('close')">
    <p class="mb-2">{{ title }}. Выберите, какую версию оставить.<template v-if="separatePublication"> Публикация не изменится.</template></p>
    <div class="legend">
      <span class="removed">− На сервере<template v-if="!separatePublication"> · v{{ remote.revision }}</template></span>
      <span class="added">+ В этой вкладке</span>
    </div>
    <pre ref="view" tabindex="0" aria-label="Различия в программах"><code><span
      v-for="(line, index) in lines" :key="index" class="row-code"
      :class="{ added: !line.remote, removed: !line.local }"
    ><i>{{ line.remote }}</i><i>{{ line.local }}</i><b>{{ !line.remote ? '+' : !line.local ? '−' : '' }}</b>{{ line.text }}</span></code></pre>
    <p v-if="locked" class="small mb-0">Сохранить свою версию можно после открытия редактора.</p>
    <template #footer>
      <footer>
        <button class="btn btn-outline-secondary" :disabled="busy" @click="emit('remote')">Взять с сервера</button>
        <button class="btn btn-primary" :disabled="busy || locked" @click="emit('local')">Сохранить мою версию</button>
      </footer>
    </template>
  </LobbyDialog>
</template>
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { draftDiff, type Draft } from '../lib/draftRecovery';
import LobbyDialog from './LobbyDialog.vue';
const props = defineProps<{ title: string; local: string; remote: Draft; busy: boolean; locked: boolean; separatePublication?: boolean }>();
const emit = defineEmits<{ close: []; remote: []; local: [] }>();
const view = ref<HTMLElement>();
const lines = computed(() => draftDiff(props.remote.code, props.local));
onMounted(() => view.value?.querySelector('.added, .removed')?.scrollIntoView({ block: 'center' }));
</script>
<style scoped>
.legend, footer { display: flex; flex-wrap: wrap; gap: .5rem; }
.legend span { padding: .2rem .55rem; font-size: .82rem; border-radius: .4rem; }
footer { justify-content: flex-end; padding-top: .75rem; }
pre { margin: .7rem 0 0; overflow: auto; max-height: 55dvh; border: 1px solid var(--agp-border); border-radius: .5rem; }
code { display: block; min-width: max-content; }
.row-code { display: block; padding: 2px .7rem; }
i, b { display: inline-block; font-style: normal; opacity: .7; width: 3.2ch; margin-right: .55rem; text-align: right; }
b { width: 1ch; }
.removed { background: #e85a5620; color: var(--agp-danger, #bd3b35); }
.added { background: var(--arena-success-soft); color: var(--agp-success); }
</style>
