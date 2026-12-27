import { computed, ref, watchEffect, type Ref } from 'vue';

const key = 'arena.tutorPanelWidth';

export function drawerSize(viewport: number, preferred = 0) {
  const min = 320;
  const max = Math.max(min, Math.min(896, Math.floor(viewport * 0.52), viewport - 640));
  const target = Number.isFinite(preferred) && preferred > 0 ? preferred : viewport / 3;
  return { min, max, width: Math.round(Math.max(min, Math.min(max, target))), mobile: viewport < 960 };
}

export function useTutorDrawer(open: Ref<boolean>, trigger: Ref<HTMLButtonElement | undefined>) {
  const preferred = ref(0);
  const viewport = ref(window.innerWidth);
  const size = computed(() => drawerSize(viewport.value, preferred.value));
  const phoneHeight = ref(window.innerHeight);
  const phoneTop = ref(0);
  const dragging = ref(false);
  let drag: { id: number; x: number; width: number } | undefined;

  function measure() {
    viewport.value = window.innerWidth;
    phoneHeight.value = window.visualViewport?.height || window.innerHeight;
    phoneTop.value = window.visualViewport?.offsetTop || 0;
  }
  watchEffect(cleanup => {
    if (!open.value) return;
    try { preferred.value = Number(localStorage.getItem(key)) || 0; } catch { /* Optional storage. */ }
    measure();
    window.addEventListener('resize', measure);
    window.visualViewport?.addEventListener('resize', measure);
    window.visualViewport?.addEventListener('scroll', measure);
    cleanup(() => {
      window.removeEventListener('resize', measure);
      window.visualViewport?.removeEventListener('resize', measure);
      window.visualViewport?.removeEventListener('scroll', measure);
      dragging.value = false;
      drag = undefined;
    });
  });
  const shell = computed(() => trigger.value?.closest<HTMLElement>('.agp-shell'));
  watchEffect(cleanup => {
    const host = shell.value;
    if (!open.value || !host) return;
    const mobile = size.value.mobile;
    if (mobile) host.inert = true;
    else host.style.setProperty('--arena-tutor-width', size.value.width + 'px');
    host.classList.toggle('tutor-resizing', dragging.value);
    cleanup(() => {
      if (mobile) host.inert = false;
      host.style.removeProperty('--arena-tutor-width');
      host.classList.remove('tutor-resizing');
    });
  });
  const style = computed(() => size.value.mobile
    ? { width: '100%', height: phoneHeight.value + 'px', top: phoneTop.value + 'px' }
    : { width: size.value.width + 'px' });

  function save() {
    try {
      if (preferred.value) localStorage.setItem(key, String(preferred.value));
      else localStorage.removeItem(key);
    } catch { /* Keep the width for this session. */ }
  }
  function start(event: PointerEvent) {
    if (event.button !== 0 || drag) return;
    (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, x: event.clientX, width: size.value.width };
    dragging.value = true;
  }
  function move(event: PointerEvent) {
    if (!drag || drag.id !== event.pointerId) return;
    const target = Math.max(size.value.min, drag.width + drag.x - event.clientX);
    preferred.value = drawerSize(viewport.value, target).width;
  }
  function finish(event: PointerEvent) {
    if (!drag || drag.id !== event.pointerId) return;
    if (drag.width !== size.value.width) save();
    drag = undefined;
    dragging.value = false;
  }
  function resize(event: KeyboardEvent) {
    const { width, min, max } = size.value;
    const values: Record<string, number> = { ArrowLeft: width + 24, ArrowRight: width - 24, Home: min, End: max };
    if (!(event.key in values)) return;
    event.preventDefault();
    event.stopPropagation();
    preferred.value = drawerSize(viewport.value, values[event.key]).width;
    save();
  }
  function reset() { preferred.value = 0; save(); }
  return { size, style, start, move, finish, resize, reset };
}
