<template>
  <div class="agp-shell" :class="{ 'agp-shell--workspace': isChromeHiddenRoute }">
    <nav v-if="route.matched.length && !isChromeHiddenRoute" class="agp-navbar">
      <div class="agp-topbar" :class="{ staff: managementItems.length }">
        <RouterLink class="agp-brand" aria-label="Арена" :to="homePath">
          <ArenaBot />
          <span class="agp-brand-copy">
            <strong>Арена</strong>
          </span>
        </RouterLink>

        <div class="agp-primary-nav" aria-label="Главная навигация">
          <RouterLink v-for="item in navigation" :key="item.path" class="agp-nav-link" :to="item.path"><AppIcon :name="item.icon" /> {{ item.label }}</RouterLink>
          <ActionMenu v-if="managementItems.length" class="agp-nav-link management"
            :class="{ 'router-link-active': managementItems.some(item => item.to === route.path) }"
            :items="managementItems" label="Управление">
            <AppIcon name="settings" /> Управление <span aria-hidden="true">▾</span>
          </ActionMenu>
        </div>

        <div
          ref="userMenuRef"
          class="agp-user-menu"
        >
          <button
            class="agp-user-trigger"
            type="button"
            :aria-expanded="isUserMenuOpen"
            :aria-label="sessionStore.isAuthenticated ? `Меню пользователя: ${sessionStore.nickname}` : 'Войти'"
            aria-controls="agp-user-popover"
            @click.stop="toggleUserMenu"
          >
            <span class="agp-user-avatar" aria-hidden="true">{{ userInitial }}</span>
            <span class="agp-user-trigger-copy">
              <strong v-if="sessionStore.isAuthenticated">{{ sessionStore.nickname }}</strong>
              <strong v-else>Войти</strong>
              <small>{{ sessionStore.isAuthenticated ? roleLabel : 'Гость' }}</small>
            </span>
            <span class="agp-user-caret" aria-hidden="true"></span>
          </button>
          <Transition name="agp-popover">
            <div v-if="isUserMenuOpen" id="agp-user-popover" class="agp-user-popover">
            <div class="agp-user-card" v-if="sessionStore.isAuthenticated">
              <strong class="d-md-none">{{ sessionStore.nickname }} · {{ roleLabel }}</strong>
              <div class="small text-muted">{{ providerLabel }}</div>
            </div>

            <RouterLink
              v-if="!sessionStore.isAuthenticated"
              class="btn btn-sm btn-primary w-100"
              :to="{ name: 'login', query: { next: route.fullPath } }"
              @click="closeUserMenu"
            >
              Войти
            </RouterLink>

            <button
              v-if="sessionStore.isAuthenticated"
              class="btn btn-sm btn-outline-danger w-100"
              @click="logout"
            >
              Выйти
            </button>
          </div>
          </Transition>
        </div>
      </div>
    </nav>

    <main class="agp-main" :class="{ 'agp-main--workspace': isWorkspaceRoute, 'agp-main--embedded': isEmbeddedRoute }">
      <RouterView v-slot="{ Component, route: currentRoute }">
        <Transition name="agp-page">
          <component :is="Component" :key="currentRoute.path" />
        </Transition>
      </RouterView>
    </main>


  </div>
</template>

<script setup lang="ts">
import ArenaBot from '../components/ArenaBot.vue';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router';
import ActionMenu from '../components/ActionMenu.vue';
import AppIcon from '../components/AppIcon.vue';
import { primaryNavigation, managementNavigation, roleLandingPath } from '../lib/roleNavigation';

import { useSessionStore } from '../stores/session';

const route = useRoute();
const router = useRouter();
const sessionStore = useSessionStore();
const userMenuRef = ref<HTMLDivElement | null>(null);
const isUserMenuOpen = ref(false);
const navigation = computed(() => primaryNavigation(sessionStore.role));
const managementItems = computed(() => managementNavigation(sessionStore.role).map(item => ({
  id: item.path, label: item.label, to: item.path,
})));
const homePath = computed(() => roleLandingPath(sessionStore.role));
const roleLabel = computed(() => {
  if (sessionStore.role === 'admin') return 'администратор';
  if (sessionStore.role === 'teacher') return 'преподаватель';
  return 'ученик';
});
const providerLabel = computed(() => {
  if (sessionStore.provider === 'geekclass') return 'Вход через GeekClass';
  if (sessionStore.provider === 'dev') return 'Учебный вход';
  return 'Сессия активна';
});
const userInitial = computed(() => {
  const source = sessionStore.isAuthenticated ? sessionStore.nickname : '?';
  return source.trim().slice(0, 1).toUpperCase() || '?';
});
const isEmbeddedRoute = computed(() => route.query.embed === '1');
const isChromeHiddenRoute = computed(() =>
  route.name === 'public-game-docs' ||
  ['login', 'task-run', 'run-watch', 'player-code', 'competition-show'].includes(String(route.name ?? '')) || (route.name === 'lobby' && ['code', 'game'].includes(String(route.query.tab))) || isEmbeddedRoute.value
);
const isWorkspaceRoute = computed(() =>
  ['login', 'task-run', 'run-watch', 'player-code', 'competition-show'].includes(String(route.name ?? '')) || (route.name === 'lobby' && ['code', 'game'].includes(String(route.query.tab)))
);

function closeUserMenu(): void {
  isUserMenuOpen.value = false;
}

function toggleUserMenu(): void {
  isUserMenuOpen.value = !isUserMenuOpen.value;
}

function handleDocumentPointerDown(event: PointerEvent): void {
  const menu = userMenuRef.value;
  if (!menu || !isUserMenuOpen.value) return;
  if (event.target instanceof Node && menu.contains(event.target)) return;
  closeUserMenu();
}

function handleDocumentKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return;
  closeUserMenu();
}

async function logout(): Promise<void> {
  await sessionStore.logout();
  closeUserMenu();
  await router.replace({ name: 'login' });
}

watch(
  () => route.fullPath,
  () => closeUserMenu(),
);

onMounted(() => {
  document.addEventListener('pointerdown', handleDocumentPointerDown);
  document.addEventListener('keydown', handleDocumentKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', handleDocumentPointerDown);
  document.removeEventListener('keydown', handleDocumentKeydown);
});
</script>

<style scoped>
.agp-primary-nav :deep(button.management) {
  width: auto;
  height: auto;
  padding: .55rem .75rem;
  font-size: .85rem;
  line-height: inherit;
  color: var(--agp-text-muted);
  border: none;
  background: transparent;
}
.agp-primary-nav :deep(button.management:is(:hover, :focus-visible, [aria-expanded="true"], .router-link-active)) {
  color: var(--agp-primary);
  background: var(--agp-primary-soft);
}
@media (max-width: 767px) {
  .agp-primary-nav :deep(button.management) { font-size: 12px; padding: 6px; gap: .25rem; }
  .staff .agp-brand-copy { display: none; }
  .agp-topbar.staff { gap: .45rem; padding-inline: .65rem; }
}
@media (max-width: 369px) {
  .staff .agp-brand { display: none; }
  .agp-topbar.staff { grid-template-columns: 1fr auto; }
}
</style>
