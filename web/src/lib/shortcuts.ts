/**
 * Every keyboard shortcut of the web UI, in one place (web/DESIGN.md, "Keyboard shortcuts"):
 * the handlers take their keys from here, and the dialog "Tastenkürzel" lists them by area.
 *
 * A key is the `KeyboardEvent.key` in lower case (`j`, `?`, `/`), or one of `enter`,
 * `shift+enter`, `mod+enter` (⌘ on Apple devices, Ctrl elsewhere) and `escape`. A shortcut has
 * one or more ways to press it, each one key or a sequence of two (`g` then `i`). A key of one
 * character without a modifier is a character key (WCAG 2.1.4): it acts only while the user has
 * them on (`session.characterKeys`), and only where nobody types (`isShortcut`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import { m } from '#lib/paraglide/messages.js';
import { reaches, SECTIONS, type Access } from '#lib/sections.ts';
import { session } from '#lib/session.svelte.ts';

/** Where a shortcut acts; the dialog lists them in these groups. */
export type ShortcutArea = 'everywhere' | 'lists' | 'document' | 'viewer' | 'dialogs';

/** The list a shortcut of the area "lists" acts in alone: the documents' or the inbox's. */
export type ShortcutPage = 'documents' | 'inbox';

export interface Shortcut {
	/** The ways to press it: each a key, or a sequence of keys one after another. */
	keys: readonly (readonly string[])[];
	area: ShortcutArea;
	label: () => string;
	/** Acts in this list alone; without one, in every list of its area. */
	page?: ShortcutPage;
	/** Only for those who reach it (`reaches`): others neither see it in the dialog nor can press
	 * it. */
	access?: Access;
	/** Acts only while its element has the focus (the page view): no switch turns it off. */
	focused?: boolean;
	/** Acts again while its key is held (`KeyboardEvent.repeat`): it moves through a list. Any
	 * other acts once. */
	repeats?: boolean;
}

/** The first key of the sequences that go to an area: G, then the area's letter. */
export const G = 'g';

const one = (...keys: string[]): readonly (readonly string[])[] => keys.map((key) => [key]);
const go = (key: string): readonly (readonly string[])[] => [[G, key]];

export const SHORTCUTS = {
	help: { keys: one('?'), area: 'everywhere', label: m.keys_help },
	search: { keys: one('/'), area: 'everywhere', label: m.keys_search },
	upload: { keys: one('u'), area: 'everywhere', label: m.keys_upload },
	listNext: { keys: one('j'), area: 'lists', label: m.keys_list_next, repeats: true },
	listPrevious: { keys: one('k'), area: 'lists', label: m.keys_list_previous, repeats: true },
	listOpen: { keys: one('enter'), area: 'lists', label: m.keys_list_open },
	listOpenPage: { keys: one('shift+enter'), area: 'lists', label: m.keys_list_open_page },
	listChoose: {
		keys: one('x'),
		area: 'lists',
		page: 'documents',
		label: m.keys_list_choose
	},
	filters: { keys: one('f'), area: 'lists', page: 'documents', label: m.keys_filters },
	inboxTabs: {
		keys: one('1', '2', '3', '4', '5', '6'),
		area: 'lists',
		page: 'inbox',
		label: m.keys_inbox_tabs
	},
	inboxSeen: { keys: one('m'), area: 'lists', page: 'inbox', label: m.inbox_seen },
	documentNext: { keys: one('j'), area: 'document', label: m.doc_next, repeats: true },
	documentPrevious: { keys: one('k'), area: 'document', label: m.doc_previous, repeats: true },
	documentBack: { keys: one('escape'), area: 'document', label: m.keys_document_back },
	documentTabs: { keys: one('1', '2', '3'), area: 'document', label: m.keys_document_tabs },
	documentEdit: { keys: one('e'), area: 'document', label: m.keys_document_edit },
	documentConfirm: { keys: one('mod+enter'), area: 'document', label: m.keys_confirm },
	documentReprocess: { keys: one('r'), area: 'document', label: m.keys_reprocess },
	documentPages: { keys: one('p'), area: 'document', label: m.keys_pages },
	documentDownload: { keys: one('d'), area: 'document', label: m.doc_download },
	documentDelete: { keys: one('#'), area: 'document', label: m.keys_delete },
	zoomIn: { keys: one('+'), area: 'viewer', label: m.keys_zoom_in, focused: true },
	zoomOut: { keys: one('-'), area: 'viewer', label: m.keys_zoom_out, focused: true },
	twoPages: { keys: one('0'), area: 'viewer', label: m.keys_two_pages, focused: true },
	dialogSubmit: { keys: one('mod+enter'), area: 'dialogs', label: m.keys_dialog_submit },
	dialogClose: { keys: one('escape'), area: 'dialogs', label: m.close }
} as const satisfies Record<string, Shortcut>;

/** Where G, then a letter goes, below the base: the overview, and the areas that have a letter. */
export const WAYS_TO: readonly { path: string; shortcut: Shortcut }[] = [
	{ path: '/', shortcut: { keys: go('h'), area: 'everywhere', label: m.overview_title } },
	...SECTIONS.flatMap(({ path, label, access, key }) =>
		key ? [{ path, shortcut: { keys: go(key), area: 'everywhere' as const, label, access } }] : []
	)
];

/** Every shortcut, in the order the dialog shows them within an area. */
export const EVERY_SHORTCUT: readonly Shortcut[] = [
	...Object.values(SHORTCUTS),
	...WAYS_TO.map(({ shortcut }) => shortcut)
];

/** The areas in the order the dialog shows them, after the page's own. */
export const AREAS: readonly ShortcutArea[] = [
	'everywhere',
	'lists',
	'document',
	'viewer',
	'dialogs'
];

const NAMED = new Set(['enter', 'shift+enter', 'mod+enter', 'escape']);

/** Whether `key` is a character key: one character, no modifier but Shift. */
export function isCharacterKey(key: string): boolean {
	return !NAMED.has(key);
}

/** Whether every way to press `shortcut` is made of character keys. */
export function isCharacterShortcut(shortcut: Shortcut): boolean {
	return shortcut.keys.every((way) => way.every(isCharacterKey));
}

/** Whether the switch of the shortcuts of a single key turns `shortcut` off: one of character
 * keys that acts on the whole page, not only on the element with the focus (WCAG 2.1.4). */
export function switchable(shortcut: Shortcut): boolean {
	return isCharacterShortcut(shortcut) && !shortcut.focused;
}

/** Whether `shortcut` acts for this user now: one with `access` only for who reaches it,
 * character keys only while the user has them on. */
export function acts(shortcut: Shortcut): boolean {
	if (!reaches(shortcut.access)) return false;
	return session.characterKeys || !switchable(shortcut);
}

/** Whether this is an Apple device, where the modifier of a shortcut is ⌘, not Ctrl. */
export function apple(): boolean {
	return typeof navigator !== 'undefined' && /Mac|iPhone|iPad|iPod/.test(navigator.userAgent);
}

/** Which way of `shortcut` `event` presses, by its place in `keys`, whichever of its keys it is;
 * -1 for none. `step` 1 asks for the key after G of a sequence. Where it may act is
 * `lib/key-shortcut.ts`'s. */
export function wayOf(event: KeyboardEvent, shortcut: Shortcut, step: 0 | 1 = 0): number {
	return shortcut.keys.findIndex((way) => way.length === step + 1 && isKey(event, way[step]));
}

/** Whether `event` is the key `key`: a character in either case without Ctrl, ⌘ or Alt (one
 * typed with AltGr, or ⌥ on an Apple device, counts as typed without), or a key that is no
 * character key with its modifiers (`isNamedKey`). */
export function isKey(event: KeyboardEvent, key: string): boolean {
	if (!isCharacterKey(key)) return isNamedKey(event, key);
	if (typeof event.key !== 'string' || event.key.toLowerCase() !== key) return false;
	return !event.metaKey && (!(event.ctrlKey || event.altKey) || characterModifier(event));
}

/** Whether the character of `event` was typed with the key that types further characters: AltGr
 * (`#` on a French keyboard), which Windows reports as Ctrl and Alt, or on an Apple device ⌥
 * alone, without ⌘ or Ctrl (`#` on a British keyboard). */
function characterModifier(event: KeyboardEvent): boolean {
	if (apple()) return event.altKey && !event.ctrlKey && !event.metaKey;
	return (
		event.getModifierState('AltGraph') || (event.ctrlKey && event.altKey && event.key.length === 1)
	);
}

/** Whether `event` is the key `key` that is no character key (`enter`, `shift+enter`,
 * `mod+enter`, `escape`); a character key is `isKey`'s. */
export function isNamedKey(event: KeyboardEvent, key: string): boolean {
	if (event.altKey || event.isComposing) return false;
	const mod = apple() ? event.metaKey : event.ctrlKey;
	const other = apple() ? event.ctrlKey : event.metaKey;
	if (other) return false;
	switch (key) {
		case 'enter':
			return event.key === 'Enter' && !mod && !event.shiftKey;
		case 'shift+enter':
			return event.key === 'Enter' && !mod && event.shiftKey;
		case 'mod+enter':
			return event.key === 'Enter' && mod && !event.shiftKey;
		case 'escape':
			return event.key === 'Escape' && !mod && !event.shiftKey;
		default:
			return false;
	}
}

/** Whether `event` is Enter in a field, on which a browser presses the button of its form. */
export function isEnterInField(event: KeyboardEvent): boolean {
	const plain = event.key === 'Enter' && !event.metaKey && !event.ctrlKey;
	return plain && event.target instanceof HTMLInputElement;
}

/** The parts of `key` as the keyboard shows them: `⌘` `↵` on Apple, `Strg` `↵` elsewhere in
 * German. */
export function keyCaps(key: string): string[] {
	const mod = apple() ? '⌘' : m.keys_key_ctrl();
	switch (key) {
		case 'enter':
			return ['↵'];
		case 'shift+enter':
			return ['⇧', '↵'];
		case 'mod+enter':
			return [mod, '↵'];
		case 'escape':
			return ['Esc'];
		case '-':
			return ['−'];
		default:
			return [key.toUpperCase()];
	}
}

/** The keys of `shortcut` as a hint in place shows them: its first way (`keyCaps`). */
export function hintCaps(shortcut: Shortcut): string[] {
	return shortcut.keys[0].flatMap(keyCaps);
}

/** The way `way` of `shortcut` as a shortcut of its own: what presses one of several elements
 * (the tab `way` + 1 of 1 to 6). */
export function oneWay(shortcut: Shortcut, way: number): Shortcut {
	return { ...shortcut, keys: [shortcut.keys[way]] };
}

/** `aria-keyshortcuts` of a shortcut (alternatives by spaces); a sequence has no such form. */
export function ariaKeys(shortcut: Shortcut): string | undefined {
	const ways = shortcut.keys.filter((way) => way.length === 1).map(([key]) => ariaKey(key));
	return ways.length > 0 ? ways.join(' ') : undefined;
}

function ariaKey(key: string): string {
	const mod = apple() ? 'Meta' : 'Control';
	switch (key) {
		case 'enter':
			return 'Enter';
		case 'shift+enter':
			return 'Shift+Enter';
		case 'mod+enter':
			return `${mod}+Enter`;
		case 'escape':
			return 'Escape';
		default:
			return key.length === 1 && /[a-z]/.test(key) ? key.toUpperCase() : key;
	}
}

/** The shortcuts of `area` the user may press, in the order of `EVERY_SHORTCUT`; with `page`, only
 * those that act there. */
export function shortcutsOf(
	area: ShortcutArea,
	reach: (access: Access) => boolean = reaches,
	page: ShortcutPage | null = null
): Shortcut[] {
	return EVERY_SHORTCUT.filter(
		(shortcut) =>
			shortcut.area === area &&
			(shortcut.access === undefined || reach(shortcut.access)) &&
			(page === null || shortcut.page === undefined || shortcut.page === page)
	);
}
