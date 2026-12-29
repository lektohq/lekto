// A stand-in for `$app/state` whose `page` a test moves with `goTo` of `page-state.svelte.ts`:
// `vi.mock('$app/state', () => import('#lib/testing/app-state.ts'))`.
export { testPage as page } from './page-state.svelte.ts';

/** The navigation under way: none, unless a test says where to, or that it is a step back
 * (`popstate`). */
export const navigating: { to: { url: URL } | null; type: string | null } = {
	to: null,
	type: null
};

/** Whether a newer version of the app is there: none, unless a test says so
 * (`vi.spyOn(updated, 'check')`). */
export const updated = { current: false, check: () => Promise.resolve(false) };
