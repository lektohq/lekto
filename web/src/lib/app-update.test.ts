// The way to a new version: a toast offers it, "Reload" lets the waiting worker take over, and
// what is unsaved asks before.
import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { beforeEach, expect, it, vi } from 'vitest';
import { version } from '$app/env';
import UnsavedGuard from '#lib/components/UnsavedGuard.svelte';
import { m } from '#lib/paraglide/messages.js';
import { leave } from '#lib/testing/leaving.ts';
import { unsaved } from '#lib/unsaved.svelte.ts';
import { startAppUpdates } from './app-update.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/env', async (original) => ({
	...(await original<typeof import('$app/env')>()),
	dev: false
}));
vi.mock('svelte-sonner', () => ({ toast: vi.fn() }));

const reload = vi.fn();
let heard: string[];
let takeOver: () => void;

/** Starts the app beside a waiting worker that holds the version `waiting`. */
async function startBeside(waiting: string): Promise<void> {
	heard = [];
	const worker = {
		postMessage: ({ type }: { type: string }, [port]: MessagePort[] = []) => {
			heard.push(type);
			if (type === 'version') port.postMessage({ version: waiting });
		}
	};
	vi.stubGlobal('navigator', {
		serviceWorker: {
			controller: {},
			ready: new Promise(() => {}),
			addEventListener: (_: string, listener: () => void) => (takeOver = listener),
			register: async () => ({ waiting: worker, addEventListener: () => {} })
		}
	});
	vi.stubGlobal('location', { ...window.location, reload });
	startAppUpdates();
	await vi.waitFor(() => expect(heard.length).toBeGreaterThan(0));
}

/** Taps "Reload" in the toast; whether the toast stays. */
async function tapReload(): Promise<boolean> {
	await vi.waitFor(() => expect(toast).toHaveBeenCalledTimes(1));
	const { action } = vi.mocked(toast).mock.calls[0][1] as unknown as {
		action: { onClick: (event: MouseEvent) => void };
	};
	const tap = new MouseEvent('click', { cancelable: true });
	action.onClick(tap);
	return tap.defaultPrevented;
}

beforeEach(() => {
	vi.mocked(toast).mockClear();
	reload.mockClear();
});

it('lets the waiting version take over on "Reload", then loads the page anew', async () => {
	await startBeside('next');
	takeOver(); // reloaded in another tab: this one stays as it is
	expect(reload).not.toHaveBeenCalled();
	await tapReload();
	await vi.waitFor(() => expect(heard).toEqual(['version', 'skip-waiting']));
	expect(reload).not.toHaveBeenCalled();
	takeOver();
	expect(reload).toHaveBeenCalledTimes(1);
});

it('says nothing where the page already runs the waiting version', async () => {
	await startBeside(version);
	await vi.waitFor(() => expect(heard).toEqual(['version', 'skip-waiting']));
	expect(toast).not.toHaveBeenCalled();
});

it('asks before it over what is unsaved: nothing takes over where one stays', async () => {
	await startBeside('next');
	render(UnsavedGuard, { dirty: true });
	const answer = async (name: string) =>
		userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name }));

	expect(await tapReload()).toBe(true); // the toast stays for later
	await answer(m.cancel());
	await vi.waitFor(() => expect(unsaved.owner).toBeNull());
	expect(heard).toEqual(['version']);

	await tapReload();
	await answer(m.unsaved_discard());
	await vi.waitFor(() => expect(heard).toEqual(['version', 'skip-waiting']));
	takeOver();
	expect(reload).toHaveBeenCalledTimes(1);
	expect(leave(null, { type: 'leave' })).toBe(false); // the browser asks no second time
});
