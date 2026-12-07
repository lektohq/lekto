// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { deviceOf } from '#lib/testing/browser.ts';
import {
	acts,
	ariaKeys,
	keyCaps,
	SHORTCUTS,
	shortcutsOf,
	switchable,
	type Shortcut,
	type ShortcutArea
} from './shortcuts.ts';

const ALL = Object.values(SHORTCUTS) as Shortcut[];

afterEach(() => session.clear());

describe('the keyboard shortcuts (web/DESIGN.md, "Keyboard shortcuts")', () => {
	it('give each key one meaning wherever it acts', () => {
		// The page's areas act beside "everywhere" and the dialogs; the page view with the focus.
		const together: ShortcutArea[][] = [
			['everywhere', 'lists'],
			['everywhere', 'document'],
			['dialogs']
		];
		for (const areas of together) {
			const keys = ALL.filter((shortcut) => areas.includes(shortcut.area)).flatMap((shortcut) =>
				shortcut.keys.map((way) => way.join(' '))
			);
			expect(keys.filter((key, index) => keys.indexOf(key) !== index)).toEqual([]);
		}
		// No key of one press starts with the G of the sequences.
		const single = ALL.flatMap((shortcut) => shortcut.keys.filter((way) => way.length === 1));
		expect(single.map(([key]) => key)).not.toContain('g');
	});

	it('act for admins only where they are the admins', () => {
		signIn('user');
		expect(acts(SHORTCUTS.goMasterData)).toBe(false);
		expect(shortcutsOf('everywhere', false)).not.toContain(SHORTCUTS.goUsers);
		signIn('admin');
		expect(acts(SHORTCUTS.goMasterData)).toBe(true);
		expect(shortcutsOf('everywhere', true)).toContain(SHORTCUTS.goUsers);
	});

	it('of a single key stop with the switch, the others and those of the focus not', () => {
		signIn('user');
		session.characterKeys = false;
		expect(acts(SHORTCUTS.listNext)).toBe(false);
		expect(acts(SHORTCUTS.goInbox)).toBe(false);
		expect(acts(SHORTCUTS.documentConfirm)).toBe(true);
		expect(acts(SHORTCUTS.documentBack)).toBe(true);
		expect(acts(SHORTCUTS.zoomIn)).toBe(true);
		expect(switchable(SHORTCUTS.zoomIn)).toBe(false);
		expect(switchable(SHORTCUTS.listOpenPage)).toBe(false);
	});

	it('show their keys as the keyboard has them', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		expect(keyCaps('mod+enter')).toEqual([m.shortcut_key_ctrl(), '↵']);
		expect(ariaKeys(SHORTCUTS.documentConfirm)).toBe('Control+Enter');
		deviceOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)');
		expect(keyCaps('mod+enter')).toEqual(['⌘', '↵']);
		expect(ariaKeys(SHORTCUTS.documentConfirm)).toBe('Meta+Enter');
		expect(keyCaps('shift+enter')).toEqual(['⇧', '↵']);
		expect(keyCaps('-')).toEqual(['−']);
		expect(keyCaps('j')).toEqual(['J']);
		expect(ariaKeys(SHORTCUTS.inboxTabs)).toBe('1 2 3 4 5 6');
		expect(ariaKeys(SHORTCUTS.listNext)).toBe('J');
		// A sequence has no form of its own.
		expect(ariaKeys(SHORTCUTS.goInbox)).toBeUndefined();
	});
});
