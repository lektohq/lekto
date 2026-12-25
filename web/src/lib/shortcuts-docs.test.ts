import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import type { Access } from './sections.ts';
import { EVERY_SHORTCUT, type Shortcut, type ShortcutArea } from './shortcuts.ts';

/** docs/use/keyboard.md names the keys of `EVERY_SHORTCUT`, area by area, and what each does. */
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

/** The rows of the tables of an area on the page: the ways to press their keys, and what they do. */
function rowsOf(area: ShortcutArea): { ways: string[]; does: string }[] {
	const section = page.split(`\n## ${SECTIONS[area]}\n`)[1]?.split('\n## ')[0] ?? '';
	return section
		.split('\n')
		.filter((line) => line.startsWith('| `'))
		.map((line) => line.slice('| '.length, -' |'.length).split(' | '))
		.map(([keys, does]) => ({ ways: waysOf(keys), does }));
}

/** What the page says a shortcut does; in a row with the keys of several, what stands in the place
 * of its key (`J`, `K`: "next, previous document"). */
function saidOf({ area, keys }: Shortcut): string {
	const way = keys[0].join(' ');
	const row = rowsOf(area).find(({ ways }) => ways.includes(way));
	if (row?.ways.length === keys.length) return row.does;
	return row?.does.split(', ')[row.ways.indexOf(way)] ?? '';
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
			const acting = EVERY_SHORTCUT.filter((shortcut) => shortcut.area === area).flatMap(
				(shortcut) => shortcut.keys.map((way) => way.join(' '))
			);
			const named = rowsOf(area).flatMap(({ ways }) => ways);
			const page = `docs/use/keyboard.md, "${heading}"`;
			expect(named.length, `${page}: keys read`).toBeGreaterThan(0);
			const lacks = acting.filter((way) => !named.includes(way));
			const unknown = named.filter((way) => !acting.includes(way));
			expect({ lacks, unknown }, page).toEqual({ lacks: [], unknown: [] });
		}
	);

	it('says of each key what the dialog of the shortcuts calls it', () => {
		const names = EVERY_SHORTCUT.map((shortcut) => [shortcut.label(), saidOf(shortcut)]);
		const otherwise = names.filter(([name, said]) => {
			// In a word of the name at least.
			const words = name.toLowerCase().match(/[a-z]{4,}/g) ?? [];
			return !words.some((word) => said.toLowerCase().includes(word));
		});
		// `Enter` in a list; "opens" is what Shift Enter does there.
		expect(otherwise).toEqual([['Open', 'shows the document, as a click does']]);
	});

	it('names who may press a key that is not for everyone', () => {
		for (const shortcut of EVERY_SHORTCUT) {
			const said = saidOf(shortcut);
			const who = Object.values(ACCESS).filter((text) => said.includes(text));
			expect(who, said).toEqual(shortcut.access ? [ACCESS[shortcut.access]] : []);
		}
	});
});
