/**
 * Whether the window's main pointer is a finger (`pointer: coarse`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import { ScreenQuery } from '#lib/screen-query.svelte.ts';

export const COARSE_POINTER_QUERY = '(pointer: coarse)';

export const coarsePointer = new ScreenQuery(COARSE_POINTER_QUERY);
