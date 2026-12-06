// How the build splits the app's code (Rolldown's `codeSplitting`, the client only): the icons the
// app imports (`@lucide/svelte/icons/…`) go in one chunk, which every page loads once. The icons of
// the icon picker stay files of their own, loaded when shown: they are not `$initial`
// (`lib/icons/lucide.ts`).
//
// Why it is built so: `.knowledge/plans/audit-frontend-fixes-5.md`.

/** The module of one Lucide icon. */
export const ICON = /[\\/]@lucide[\\/]svelte[\\/]dist[\\/]icons[\\/]/;

/** @returns {{ groups: { name: string; test: RegExp; tags: '$initial'[] }[] }} */
export function codeSplitting() {
	return { groups: [{ name: 'icons', test: ICON, tags: ['$initial'] }] };
}
