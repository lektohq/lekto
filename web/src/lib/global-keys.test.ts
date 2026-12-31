// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { globalKeys, SEQUENCE_MS } from './global-keys.ts';

let now = 0;
const actions = { help: vi.fn(), upload: vi.fn(), go: vi.fn() };
const handle = globalKeys(actions, () => now);

/** Presses `key` on the page, as the window hears it in its capture phase. */
function press(key: string, init: KeyboardEventInit = {}): KeyboardEvent {
	const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...init });
	document.body.dispatchEvent(event);
	return event;
}

beforeEach(() => {
	window.addEventListener('keydown', handle, { capture: true });
	signIn('user');
	now = 0;
	// Whatever went before ends with a key that is not G.
	press('Escape');
});

afterEach(() => {
	window.removeEventListener('keydown', handle, { capture: true });
	session.clear();
	vi.clearAllMocks();
});

describe('the shortcuts of every page', () => {
	it('show all shortcuts, and upload', () => {
		expect(press('?').defaultPrevented).toBe(true);
		expect(actions.help).toHaveBeenCalledOnce();
		press('u');
		expect(actions.upload).toHaveBeenCalledOnce();
	});

	it('go to an area by G and a letter, within a moment', () => {
		press('g');
		now += SEQUENCE_MS;
		press('i');
		expect(actions.go).toHaveBeenCalledWith('/ui/inbox');
		press('g');
		press('h');
		expect(actions.go).toHaveBeenLastCalledWith('/ui/');
		press('g');
		now += SEQUENCE_MS + 1;
		press('d');
		expect(actions.go).toHaveBeenCalledTimes(2);
	});

	it.each([
		['d', 'documents'],
		['s', 'spaces'],
		['r', 'rules'],
		['w', 'webhooks']
	])('lead by G and %s to the %s', (letter, area) => {
		press('g');
		press(letter);
		expect(actions.go).toHaveBeenCalledExactlyOnceWith(`/ui/${area}`);
	});

	it('take the key after G, also where it leads nowhere for the user', () => {
		press('g');
		expect(press('u').defaultPrevented).toBe(true);
		expect(actions.upload).not.toHaveBeenCalled();
		expect(actions.go).not.toHaveBeenCalled();
		press('g');
		expect(press('q').defaultPrevented).toBe(true);
		signIn('admin');
		press('g');
		press('u');
		expect(actions.go).toHaveBeenCalledWith('/ui/admin/users');
	});

	it('act once while a key is held, and wait for the key after a held G', () => {
		press('?');
		press('?', { repeat: true });
		expect(actions.help).toHaveBeenCalledOnce();
		press('g');
		press('g', { repeat: true });
		press('g', { repeat: true });
		press('i');
		expect(actions.go).toHaveBeenCalledWith('/ui/inbox');
	});

	it('let go of G with Esc, and wait for the key after Shift', () => {
		press('g');
		// The page behind does not hear this Esc.
		expect(press('Escape').defaultPrevented).toBe(true);
		press('i');
		expect(actions.go).not.toHaveBeenCalled();
		press('g');
		press('Shift', { shiftKey: true });
		press('i');
		expect(actions.go).toHaveBeenCalledWith('/ui/inbox');
	});

	it('do nothing while the shortcuts of a single key are off or one types', () => {
		session.characterKeys = false;
		press('?');
		press('g');
		press('i');
		expect(actions.help).not.toHaveBeenCalled();
		expect(actions.go).not.toHaveBeenCalled();
		session.characterKeys = true;
		document.body.innerHTML = '<input />';
		const type = (key: string) =>
			document
				.querySelector('input')!
				.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
		type('u');
		expect(actions.upload).not.toHaveBeenCalled();
		// The field took the focus after the G.
		press('g');
		type('i');
		expect(actions.go).not.toHaveBeenCalled();
		document.body.innerHTML = '';
	});
});
