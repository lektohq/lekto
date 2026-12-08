import { describe, expect, it } from 'vitest';
import { CURATED, CURATED_NAMES } from './curated.ts';
import { CURATED_MODULE_NAMES, curatedModule } from './curated-modules.ts';
import { iconLabel } from './labels.ts';
import { loadIcon as loadAny } from './load.ts';
import { ICON_NAMES, isIcon, loadIcon } from './lucide.ts';
import { currentName, RENAMED } from './renamed.ts';
import { SEARCH_LIMIT, searchIcons } from './search.ts';
import { WORDS as DE } from './words.de.ts';
import { WORDS as EN } from './words.en.ts';

const ALIASES_SOURCE = import.meta.glob<string>('./aliases.js', {
	base: '/node_modules/@lucide/svelte/dist/aliases',
	query: '?raw',
	import: 'default',
	eager: true
})['./aliases.js'];

/** The names Lucide keeps as aliases, each with the icon it stands for now, as its own
 * `aliases.js` lists them: `// <Icon> aliases`, then the old file names under it. */
function lucideAliases(): Map<string, string> {
	const byWords = new Map(ICON_NAMES.map((name) => [name.replaceAll('-', ''), name]));
	const aliases = new Map<string, string>();
	let target: string | undefined;
	for (const line of ALIASES_SOURCE.split('\n')) {
		const heading = /^\/\/ (\w+) aliases$/.exec(line);
		if (heading) target = byWords.get(heading[1].toLowerCase());
		const old = /default as \w+ \} from '\.\.\/icons\/([^']+)\.js'/.exec(line);
		if (old && target) aliases.set(old[1], target);
	}
	return aliases;
}

/** The names Lucide 1.72 renamed, which a contact or document type may still carry. */
const RENAMED_IN_LUCIDE_1_72 = [
	'archive-restore',
	'badge-alert',
	'battery-warning',
	'bold',
	'book-alert',
	'circle-alert',
	'circle-arrow-out-down-left',
	'circle-arrow-out-down-right',
	'circle-arrow-out-up-left',
	'circle-arrow-out-up-right',
	'circle-parking',
	'circle-parking-off',
	'clock-alert',
	'cloud-alert',
	'copyright',
	'heading',
	'mail-warning',
	'message-circle-warning',
	'message-square-warning',
	'music',
	'music-2',
	'music-3',
	'music-4',
	'octagon-alert',
	'search-alert',
	'shield-alert',
	'square-arrow-out-down-left',
	'square-arrow-out-down-right',
	'square-arrow-out-up-left',
	'square-arrow-out-up-right',
	'square-m',
	'square-parking',
	'square-parking-off',
	'triangle-alert'
];

describe('icons', () => {
	it('come from the build, each loaded on its own', async () => {
		expect(ICON_NAMES.length).toBeGreaterThan(1000);
		expect(isIcon('house') && !isIcon('no-such-icon')).toBe(true);
		expect(await loadIcon('house')).not.toBeNull();
		expect(await loadIcon('no-such-icon')).toBeNull();
	});

	it('offer 170 known ones by eleven areas, with words in both languages', () => {
		expect(CURATED.length).toBe(11);
		expect(CURATED_NAMES.length).toBe(170);
		expect(new Set(CURATED_NAMES).size).toBe(170);
		expect(CURATED_NAMES.filter((name) => !isIcon(name))).toEqual([]);
		expect(Object.keys(DE).sort()).toEqual([...CURATED_NAMES].sort());
		expect(Object.keys(EN).sort()).toEqual([...CURATED_NAMES].sort());
	});

	it('offered first load from a small map of their own, any other from the index', async () => {
		expect([...CURATED_MODULE_NAMES].sort()).toEqual([...CURATED_NAMES].sort());
		expect(curatedModule('piggy-bank')).toBeDefined();
		expect(curatedModule('rocket')).toBeUndefined();
		expect(await loadAny('piggy-bank')).toBe(await loadIcon('piggy-bank'));
		expect(await loadAny('rocket')).toBe(await loadIcon('rocket'));
		expect(await loadAny('no-such-icon')).toBeNull();
	});

	it('keep a name Lucide renamed: it loads the icon of the name now', async () => {
		expect(Object.keys(RENAMED).filter((name) => ICON_NAMES.includes(name))).toEqual([]);
		expect(Object.values(RENAMED).filter((name) => !isIcon(name))).toEqual([]);
		expect(isIcon('music')).toBe(true);
		expect(ICON_NAMES).not.toContain('music');
		expect(await loadIcon('music')).toBe(await loadIcon('eighth-notes'));
		expect(await loadAny('triangle-alert')).toBe(await loadAny('triangle-exclamation-point'));
	});

	it('map each renamed name to the icon Lucide itself names as its alias', () => {
		const aliases = lucideAliases();
		expect(aliases.size).toBeGreaterThan(200);
		// Every entry is an alias of Lucide, for the icon Lucide gives it.
		for (const [old, now] of Object.entries(RENAMED))
			expect([old, aliases.get(old)]).toEqual([old, now]);
		// Every name Lekto stored before the rename is kept, with that icon.
		for (const old of RENAMED_IN_LUCIDE_1_72)
			expect([old, currentName(old)]).toEqual([old, aliases.get(old)]);
	});

	it('are labelled by their first word, a name the map lacks by itself', () => {
		expect(iconLabel('house')).toBe(`${EN.house.split(' ')[0]} (house)`);
		expect(iconLabel('constructor')).toBe('constructor');
		expect(iconLabel('no-such-icon')).toBe('no-such-icon');
	});

	it('are found by words in either language, then by their name', () => {
		expect(searchIcons('Auto').names.slice(0, 2)).toEqual(['car', 'car-front']);
		expect(searchIcons('car').names.slice(0, 2)).toEqual(['car', 'car-front']);
		expect(searchIcons('heart pulse').names[0]).toBe('heart-pulse');
		expect(searchIcons('Steuer').names).toContain('calculator');
		// Beyond the ones offered first, every Lucide icon by its name.
		expect(searchIcons('rocket').names).toContain('rocket');
		expect(searchIcons('  ').names).toEqual([]);
		expect(searchIcons('zzzz-nothing').total).toBe(0);
		const many = searchIcons('a');
		expect(many.names.length).toBe(SEARCH_LIMIT);
		expect(many.total).toBeGreaterThan(SEARCH_LIMIT);
	});
});
