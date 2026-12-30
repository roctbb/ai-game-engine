<template>
  <section class="agp-grid game-docs-page">
    <ArenaTutor v-if="game && (game.mode === 'single_task' || docsLobby)" :game-id="game.game_id"
      :lobby-id="docsLobby" :rules-only="!docsLobby" outside-editor slot="rules" code="" />
    <header class="game-docs-head">
      <RouterLink v-if="!gameSlug" class="btn btn-outline-secondary" :to="backTarget">← Назад</RouterLink>
      <h1>{{ title || 'Условие и API' }}</h1>
      <PublicDocsLink v-if="game && docs && !pages.length" :game-slug="docs.slug" />
    </header>
    <p v-if="errorMessage" role="alert" class="text-danger">{{ errorMessage }}</p>
    <LoadingSkeleton v-if="isLoading" :count="2" layout="list" label="Загрузка документации" />
    <template v-else-if="docs">
      <article v-if="!pages.length && docs.player_instruction" class="agp-card game-doc-section"><MarkdownContent :source="docs.player_instruction" /></article>
      <p v-if="!docs.links.length && !docs.player_instruction" class="text-muted">Документация пока не добавлена.</p>
      <article v-for="(link, i) in docs.links" :key="link.path" class="agp-card game-doc-section">
        <GuideBook v-if="i === 0 && pages.length" :pages="pages" :game-slug="docs.slug">
          <template v-if="game" #actions="{ section }">
            <PublicDocsLink :game-slug="game.slug" :section="section" />
          </template>
        </GuideBook>
        <template v-else>
          <h2>{{ link.title }}</h2>
          <MarkdownContent v-if="link.content" navigation="page" :game-slug="docs.slug" :source="link.content.replace(/^# [^\n]+\n+/, '')" />
          <p v-else class="text-muted">Документ недоступен.</p>
        </template>
      </article>
    </template>
  </section>
</template>

<script setup lang="ts">
import ArenaTutor from '../components/ArenaTutor.vue';
import LoadingSkeleton from '../components/LoadingSkeleton.vue';
import { computed, onMounted, ref, watch } from 'vue';
import { RouterLink, useRoute } from 'vue-router';

import PublicDocsLink from '../components/PublicDocsLink.vue';
import MarkdownContent from '../components/MarkdownContent.vue';
import GuideBook from '../components/GuideBook.vue';
import { guidePages } from '../lib/guidePages';
import {
  getGame, getGameDocs, getPublicGameDocs, isApiErrorStatus,
  type GameDocumentationContentDto, type GameDto,
} from '../lib/api';

const props = defineProps<{ gameSlug?: string }>();
const route = useRoute();

const docsLobby = computed(() => typeof route.query.lobby_id === 'string' ? route.query.lobby_id : undefined);
const game = ref<GameDto | null>(null);
const title = ref('');
watch(title, (value, _, onCleanup) => {
  if (!props.gameSlug) return;
  const previous = document.title;
  document.title = `${value} · Правила`;
  onCleanup(() => { document.title = previous; });
});
const docs = ref<GameDocumentationContentDto | null>(null);
const pages = computed(() => guidePages(docs.value?.links[0]?.content || ''));
const isLoading = ref(false);
const errorMessage = ref('');
const backTarget = computed(() => {
  const id = gameId();
  if (route.query.from === 'task' && id) {
    return { name: 'task-run', params: { gameId: id } };
  }
  if (route.query.from === 'lobby' && typeof route.query.lobby_id === 'string') {
    return { name: 'lobby', params: { lobbyId: route.query.lobby_id } };
  }
  return game.value?.mode === 'single_task' && id ? { name: 'task', params: { gameId: id } } : { name: 'lobbies' };
});

function gameId(): string {
  return String(route.params.gameId || '').trim();
}

onMounted(async () => {
  const id = gameId();
  if (!props.gameSlug && !id) {
    errorMessage.value = 'Не найдена игра для документации';
    return;
  }
  isLoading.value = true;
  errorMessage.value = '';
  try {
    if (props.gameSlug) {
      const publicDocs = await getPublicGameDocs(props.gameSlug);
      title.value = publicDocs.title;
      docs.value = publicDocs;
      return;
    }
    const [freshGame, freshDocs] = await Promise.all([getGame(id), getGameDocs(id)]);
    game.value = freshGame;
    title.value = freshGame.title;
    docs.value = freshDocs;
  } catch (error) {
    if (props.gameSlug && isApiErrorStatus(error, 404)) {
      errorMessage.value = 'Игра не найдена.';
    } else {
      errorMessage.value = !props.gameSlug && error instanceof Error ? error.message : 'Не удалось загрузить документацию';
    }
  } finally {
    isLoading.value = false;
  }
});
</script>

<style scoped>
.game-docs-page { max-width: 1040px; margin-inline: auto; gap: 16px; }
.game-docs-head { display: flex; align-items: center; gap: 16px; padding-bottom: 8px; }
.game-docs-head h1 { margin: 0; min-width: 0; }
.game-docs-head .btn { flex: none; }
.game-doc-section { padding: 24px; min-width: 0; }
.game-doc-section h2 { margin: 0 0 16px; }
@media (max-width: 767px) { .game-doc-section { padding: 16px; } .game-docs-head { align-items: flex-start; } }
</style>
