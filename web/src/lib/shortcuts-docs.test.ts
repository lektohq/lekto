import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import type { Access } from './sections.ts';
import { SHORTCUTS, type Shortcut, type ShortcutArea } from './shortcuts.ts';

/** docs/use/keyboard.md names the keys of `SHORTCUTS`, area by area. */
const page = readFileSync(resolve(process.cwd(), '../docs/use/keyboard.md'), 'utf8');

const SECTIONS: Record<ShortcutArea, string> = {
	everywhere: 'Everywhere',
	lists: 'Lists',
	document: 'A document',
	viewer: 'The page view',
	dialogs: 'Dialogs and editors'
};

const KEYS: Record<string, string> = {
	'⌘ Enter': 'mod+enter',
	'Shift Enter': 'shift+enter',
	Enter: 'enter',
	Esc: 'escape',
	'−': '-'
};

/** The ways to press the keys a cell writes: `J`, `K`; `G` then `H`; `1` … `6`. */
function waysOf(cell: string): string[] {
	const keys = [...cell.matchAll(/`([^`]+)`/g)].map(([, key]) => KEYS[key] ?? key.toLowerCase());
	if (cell.includes('` then `')) return [keys.join(' ')];
	if (cell.includes('` … `')) {
		const [first, last] = keys.map(Number);
		return Array.from({ length: last - first + 1 }, (_, i) => String(first + i));
	}
	return keys;
}

/** The ways the tables of a section of the page name. */
function documented(heading: string): string[] {
	const section = page.split(`\n## ${heading}\n`)[1]?.split('\n## ')[0] ?? '';
	return section
		.split('\n')
		.filter((line) => line.startsWith('| `'))
		.flatMap((line) => waysOf(line.split(' | ')[0]));
}

/** Whom the page names beside a key that only some may press. */
const ACCESS: Record<Access, string> = {
	admin: '(admins)',
	master_data: '(who may create master data)'
};

describe('the page of the keyboard shortcuts', () => {
	it.each(Object.entries(SECTIONS) as [ShortcutArea, string][])(
		'names the keys of the area %s',
		(area, heading) => {
			const acting = Object.values(SHORTCUTS as Record<string, Shortcut>)
				.filter((shortcut) => shortcut.area === area)
				.flatMap((shortcut) => shortcut.keys.map((way) => way.join(' ')));
			const named = documented(heading);
			const page = `docs/use/keyboard.md, "${heading}"`;
			expect(named.length, `${page}: keys read`).toBeGreaterThan(0);
			const lacks = acting.filter((way) => !named.includes(way));
			const unknown = named.filter((way) => !acting.includes(way));
			expect({ lacks, unknown }, page).toEqual({ lacks: [], unknown: [] });
		}
	);

	it('names who may press a key that is not for everyone', () => {
		const rows = page.split('\n').filter((line) => line.startsWith('| `'));
		for (const shortcut of Object.values(SHORTCUTS as Record<string, Shortcut>)) {
			const way = shortcut.keys[0].join(' ');
			// A chord stands once on the page; only those lead to an area.
			const row =
				way.startsWith('g ') && rows.find((line) => waysOf(line.split(' | ')[0])[0] === way);
			if (!row) continue;
			const who = Object.values(ACCESS).filter((text) => row.includes(text));
			expect(who, row).toEqual(shortcut.access ? [ACCESS[shortcut.access]] : []);
		}
	});
});
