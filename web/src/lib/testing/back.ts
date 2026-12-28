import { flushSync } from 'svelte';
import { vi } from 'vitest';
import { entryShown, goInHistory } from '#lib/open-layers.svelte.ts';

/**
 * The browser's own history for tests of the back button: jsdom goes through its entries as a
 * browser does, one step after another and each a moment later. The entries carry the number
 * SvelteKit gives them, which `lib/open-layers.svelte.ts` counts by.
 */
const METADATA = 'sveltekit:metadata';

let numbers = 0;

/** The number of the entry the browser stands at. */
export const entryNumber = (): number | undefined => history.state?.[METADATA]?.historyIndex;

/** The app opens a page: a new entry after the one the browser stands at. It `shows` it, which the
 * root layout tells the module. */
export function openPage({ shows = entryShown }: { shows?: () => void } = {}): number {
	numbers = (entryNumber() ?? numbers) + 1;
	history.pushState({ [METADATA]: { historyIndex: numbers } }, '', `/ui/page-${numbers}`);
	shows();
	return numbers;
}

/** Until the steps under way are done, and what they closed is gone. */
export async function arrived(): Promise<void> {
	// One after another: a step may lead to the next one.
	for (let step = 0; step < 8; step++) await new Promise((resolve) => setTimeout(resolve));
	flushSync();
}

/** The person presses the browser's back button. */
export async function pressBack(): Promise<void> {
	history.back();
	await arrived();
}

/** Whether the next press is one step alone: nothing over the page takes it back or goes another. */
export async function stepStands(): Promise<boolean> {
	openPage();
	openPage();
	goInHistory(-1); // consumes one of the app's own that a test before sent nowhere
	await arrived();
	const here = openPage();
	const go = vi.spyOn(history, 'go').mockClear();
	await pressBack();
	return entryNumber() === here - 1 && go.mock.calls.length === 0;
}
