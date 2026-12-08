/**
 * The shortcuts that act on every page (`lib/shortcuts.ts`, area "everywhere"): `?` shows them
 * all, U uploads, G then a letter goes to an area. The second key of a sequence counts within
 * `SEQUENCE_MS`; it is taken whatever it is, so G then U never uploads. Esc lets go of it; a held
 * G waits for it still.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import { BASE } from '#lib/base.ts';
import { isShortcut } from '#lib/key-shortcut.ts';
import { acts, SHORTCUTS, type Shortcut, type ShortcutName } from '#lib/shortcuts.ts';

export const SEQUENCE_MS = 1500;

/** Where G then a key leads, below the base. */
export const GO_TARGETS = {
	goOverview: '/',
	goInbox: '/inbox',
	goDocuments: '/documents',
	goSpaces: '/spaces',
	goRules: '/rules',
	goWebhooks: '/webhooks',
	goMasterData: '/admin/master-data',
	goUsers: '/admin/users'
} as const satisfies Partial<Record<ShortcutName, string>>;

export interface GlobalActions {
	help(): void;
	upload(): void;
	go(path: string): void;
}

const key = (shortcut: Shortcut) => shortcut.keys[0][0];

const MODIFIERS = new Set(['Shift', 'Control', 'Alt', 'Meta', 'CapsLock', 'AltGraph']);

/** A `keydown` handler for the window, in the capture phase: it acts before the pages' own
 * handlers, and a key it took is taken from them (`defaultPrevented`). */
export function globalKeys(actions: GlobalActions, now: () => number = Date.now) {
	let started: number | null = null;

	return (event: KeyboardEvent) => {
		if (started !== null && !MODIFIERS.has(event.key) && !event.repeat) {
			const within = now() - started <= SEQUENCE_MS;
			started = null;
			if (within && event.key === 'Escape') {
				event.preventDefault();
				return;
			}
			if (within) {
				for (const [name, path] of Object.entries(GO_TARGETS)) {
					const shortcut = SHORTCUTS[name as keyof typeof GO_TARGETS];
					if (isShortcut(event, shortcut.keys[0][1])) {
						event.preventDefault();
						if (acts(shortcut)) actions.go(`${BASE}${path}`);
						return;
					}
				}
				// Another key after G: taken too, so it does not act on its own.
				if (event.key.length === 1 && isShortcut(event, event.key.toLowerCase())) {
					event.preventDefault();
					return;
				}
			}
		}
		if (isShortcut(event, SHORTCUTS.goInbox.keys[0][0]) && acts(SHORTCUTS.goInbox)) {
			event.preventDefault();
			started = now();
		} else if (isShortcut(event, key(SHORTCUTS.help)) && acts(SHORTCUTS.help)) {
			event.preventDefault();
			actions.help();
		} else if (isShortcut(event, key(SHORTCUTS.upload)) && acts(SHORTCUTS.upload)) {
			event.preventDefault();
			actions.upload();
		}
	};
}
