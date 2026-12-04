/**
 * Whether the window's main pointer is a finger (`pointer: coarse`): there a field that takes the
 * focus brings up the keyboard of the screen, which covers what a tap just changed.
 */
import { ScreenQuery } from '#lib/screen-query.svelte.ts';

export const COARSE_POINTER_QUERY = '(pointer: coarse)';

export const coarsePointer = new ScreenQuery(COARSE_POINTER_QUERY);
