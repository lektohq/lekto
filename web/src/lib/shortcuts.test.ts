// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
import { afterEach, describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { deviceOf } from '#lib/testing/browser.ts';
import {
	acts,
	ariaKeys,
	EVERY_SHORTCUT,
	G,
	hintCaps,
	isCharacterShortcut,
	isNamedKey,
	keyCaps,
	SHORTCUTS,
	shortcutsOf,
	switchable,
	type Shortcut,
	type ShortcutArea,
	wayOf,
	WAYS_TO
} from './shortcuts.ts';

const ALL = EVERY_SHORTCUT;
const to = (path: string): Shortcut => WAYS_TO.find((way) => way.path === path)!.shortcut;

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
		// No key of one press is the G of the sequences, which all start with it.
		const single = ALL.flatMap((shortcut) => shortcut.keys.filter((way) => way.length === 1));
		expect(single.map(([key]) => key)).not.toContain(G);
		const sequences = ALL.flatMap((shortcut) => shortcut.keys.filter((way) => way.length > 1));
		expect(sequences.every(([first]) => first === G)).toBe(true);
	});

	it('know an event by any of their keys, the key after G by its step', () => {
		const key = (init: KeyboardEventInit) => new KeyboardEvent('keydown', init);
		expect(wayOf(key({ key: '3' }), SHORTCUTS.documentTabs)).toBe(2);
		expect(wayOf(key({ key: 'J' }), SHORTCUTS.listNext)).toBe(0);
		expect(wayOf(key({ key: 'j', ctrlKey: true }), SHORTCUTS.listNext)).toBe(-1);
		expect(wayOf(key({ key: 'Escape' }), SHORTCUTS.documentBack)).toBe(0);
		expect(wayOf(key({ key: 'i' }), to('/inbox'))).toBe(-1);
		expect(wayOf(key({ key: 'i' }), to('/inbox'), 1)).toBe(0);
	});

	it('act for admins only where they are the admins', () => {
		signIn('user');
		expect(acts(to('/admin/master-data'))).toBe(false);
		expect(shortcutsOf('everywhere')).not.toContain(to('/admin/users'));
		signIn('user', { roles: ['manage:tags_create'] });
		expect(acts(to('/admin/master-data'))).toBe(true);
		expect(acts(to('/admin/users'))).toBe(false);
		signIn('admin');
		expect(acts(to('/admin/master-data'))).toBe(true);
		expect(shortcutsOf('everywhere')).toContain(to('/admin/users'));
	});

	it('of one list stand only with that list, and with every list where none is asked', () => {
		const lists = (page?: 'documents' | 'inbox') => shortcutsOf('lists', () => false, page);
		expect(lists('inbox')).not.toContain(SHORTCUTS.filters);
		expect(lists('inbox')).toContain(SHORTCUTS.inboxSeen);
		expect(lists('documents')).not.toContain(SHORTCUTS.inboxTabs);
		expect(lists('documents')).toContain(SHORTCUTS.filters);
		expect(lists()).toEqual(expect.arrayContaining([SHORTCUTS.listChoose, SHORTCUTS.inboxSeen]));
		expect(lists('inbox')).toContain(SHORTCUTS.listNext);
		expect(lists('documents')).toContain(SHORTCUTS.listNext);
	});

	it('of a single key stop with the switch, the others and those of the focus not', () => {
		signIn('user');
		session.characterKeys = false;
		expect(acts(SHORTCUTS.listNext)).toBe(false);
		expect(acts(to('/inbox'))).toBe(false);
		expect(acts(SHORTCUTS.documentConfirm)).toBe(true);
		expect(acts(SHORTCUTS.documentBack)).toBe(true);
		expect(acts(SHORTCUTS.zoomIn)).toBe(true);
		// Of the character keys, those of the page view alone are left.
		const left = ALL.filter((shortcut) => isCharacterShortcut(shortcut) && acts(shortcut));
		expect(new Set(left.map(({ area }) => area))).toEqual(new Set(['viewer']));
		expect(switchable(SHORTCUTS.zoomIn)).toBe(false);
		expect(switchable(SHORTCUTS.listOpenPage)).toBe(false);
	});

	it('take no Enter that ends a composition', () => {
		const enter = (isComposing: boolean) =>
			new KeyboardEvent('keydown', { key: 'Enter', isComposing });
		expect(isNamedKey(enter(false), 'enter')).toBe(true);
		expect(isNamedKey(enter(true), 'enter')).toBe(false);
	});

	it('take Enter and Esc only without a modifier they do not name', () => {
		const is = (key: string, name: string, held: KeyboardEventInit) =>
			isNamedKey(new KeyboardEvent('keydown', { key, ...held }), name);
		for (const [agent, other] of [
			['Mozilla/5.0 (Windows NT 10.0; Win64; x64)', { metaKey: true }],
			['Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)', { ctrlKey: true }]
		] as const) {
			deviceOf(agent);
			expect([is('Enter', 'enter', {}), is('Escape', 'escape', {})]).toEqual([true, true]);
			for (const held of [other, { altKey: true }, { shiftKey: true }]) {
				expect(is('Enter', 'enter', held), JSON.stringify(held)).toBe(false);
				expect(is('Escape', 'escape', held), JSON.stringify(held)).toBe(false);
			}
		}
	});

	it('show their keys as the keyboard has them', () => {
		deviceOf('Mozilla/5.0 (Windows NT 10.0; Win64; x64)');
		expect(keyCaps('mod+enter')).toEqual([m.keys_key_ctrl(), '↵']);
		expect(ariaKeys(SHORTCUTS.documentConfirm)).toBe('Control+Enter');
		deviceOf('Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0)');
		expect(keyCaps('mod+enter')).toEqual(['⌘', '↵']);
		expect(ariaKeys(SHORTCUTS.documentConfirm)).toBe('Meta+Enter');
		expect(keyCaps('shift+enter')).toEqual(['⇧', '↵']);
		expect(keyCaps('-')).toEqual(['−']);
		expect(keyCaps('j')).toEqual(['J']);
		// A hint shows the first way alone.
		expect(hintCaps(SHORTCUTS.documentTabs)).toEqual(['1']);
		expect(hintCaps(to('/inbox'))).toEqual(['G', 'I']);
		expect(ariaKeys(SHORTCUTS.inboxTabs)).toBe('1 2 3 4 5 6');
		expect(ariaKeys(SHORTCUTS.listNext)).toBe('J');
		// A sequence has no form of its own.
		expect(ariaKeys(to('/inbox'))).toBeUndefined();
	});
});
