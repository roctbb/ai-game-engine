import 'bootstrap/dist/css/bootstrap.min.css';
import { createPinia } from 'pinia';
import { createApp } from 'vue';

import App from './App.vue';
import { request, storeSessionId } from './lib/api';
import { installProfiles, type GameProfile } from './lib/gameProfile';
import { router } from './router';
import { useSessionStore } from './stores/session';
import './style.css';
import './styles/catalog.css';
import './styles/interaction.css';
import './styles/responsive.css';
import './styles/workspace.css';
import './styles/arena.css';
import { dialogFocus } from './lib/dialogFocus';
import { internalNextPath, roleLandingPath } from './lib/roleNavigation';

const app = createApp(App);
const pinia = createPinia();
app.use(pinia);
app.directive('dialog-focus', dialogFocus);

// Only public presentation data. A rolling deployment may still serve an
// older API. Keep the bundled defaults available in that case.
const profilesReady = request<Record<string, GameProfile>>('/public/games/presentation', {
  credentials: 'omit', signal: AbortSignal.timeout?.(1800),
}).then(installProfiles).catch(() => undefined);

const sessionStore = useSessionStore(pinia);
let sessionReady: Promise<void> | undefined;

router.beforeEach(async (to) => {
  if (to.name === 'public-game-docs') { await profilesReady; return true; }

  const callbackSessionId = (Array.isArray(to.query.session_id)
    ? to.query.session_id[0]
    : to.query.session_id)?.trim();
  if (callbackSessionId) storeSessionId(callbackSessionId);
  sessionReady ??= sessionStore.bootstrap();
  await Promise.all([sessionReady, profilesReady]);

  if (callbackSessionId) {
    await sessionStore.refreshMe();
    const query = { ...to.query };
    delete query.session_id;
    return { path: to.path, query, hash: to.hash, replace: true };
  }

  if (to.meta.public) {
    if (to.name === 'login' && sessionStore.isAuthenticated) {
      return internalNextPath(to.query.next, roleLandingPath(sessionStore.role));
    }
    return true;
  }

  if (!sessionStore.isAuthenticated) {
    return { name: 'login', query: { next: to.fullPath } };
  }

  if (to.name === 'home') return roleLandingPath(sessionStore.role);
  if (to.name === 'lobbies' && to.query.all !== undefined) {
    const query = { ...to.query };
    delete query.all;
    return { name: 'lobbies', query, hash: to.hash, replace: true };
  }

  const allowedRoles = Array.isArray(to.meta.roles) ? to.meta.roles : [];
  if (
    allowedRoles.length > 0 &&
    !allowedRoles.includes(sessionStore.role)
  ) {
    return { path: roleLandingPath(sessionStore.role), replace: true };
  }

  return true;
});

app.use(router);

app.mount('#app');
