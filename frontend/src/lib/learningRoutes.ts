import { gameProfile } from './gameProfile';

export const learningRoutes = {
  get: (slug: string) => gameProfile(slug).route,
  has: (slug: string) => !!gameProfile(slug).route,
};

export function routeOrder(a: { slug: string }, b: { slug: string }): number {
  return (learningRoutes.get(a.slug)?.order ?? 100) - (learningRoutes.get(b.slug)?.order ?? 100);
}
