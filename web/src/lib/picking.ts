/**
 * What the pickers share: a choice of several values turned on or off, and a typed query held
 * against the labels of the options. One rule for every search in this browser, the pickers,
 * the tags and the master data lists alike: every word of the query stands somewhere in what
 * an option is about, regardless of case and of the order of the words ("Bäckerei Muster"
 * finds "Muster Bäckerei").
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { nameKey } from '#lib/name-key.ts';

/** `selected` with `value` in it (`on`) or without it. */
export function toggled(selected: readonly string[], value: string, on: boolean): string[] {
	return on ? [...selected, value] : selected.filter((entry) => entry !== value);
}

/** `options`, then what was made from a picker (`made`, a contact made from its search) that
 * they do not hold yet: what was made shows until the list it belongs to, loaded again, holds
 * it. */
export function withMade<T>(
	options: readonly T[],
	made: readonly T[],
	key: (entry: T) => string
): T[] {
	const known = new Set(options.map(key));
	return [...options, ...made.filter((entry) => !known.has(key(entry)))];
}

/** Whether `query` may become a new entry beside `names`: something typed that none of them is
 * (regardless of case and surrounding spaces). */
export function nameFree(names: readonly string[], query: string): boolean {
	const wanted = nameKey(query);
	return wanted !== '' && !names.some((name) => nameKey(name) === wanted);
}

/** A query as it is held against the options: trimmed, regardless of case. */
export function searchWords(query: string): string {
	return query.trim().toLocaleLowerCase();
}

/** Whether `text` holds every word of `words` (from `searchWords`); no words match everything. */
export function matchesWords(text: string, words: string): boolean {
	const held = text.toLocaleLowerCase();
	return words.split(/\s+/).every((word) => held.includes(word));
}

/** A part of a text, marked where a word of a search stands. */
export interface MarkedPart {
	text: string;
	marked: boolean;
}

/** `text` in parts, marked where each word of `words` (from `searchWords`) first stands,
 * regardless of case. Each word is sought in `text` as it stands, not in its lower case: a
 * letter whose lower case is longer ("İ") moves no mark. */
export function markedWords(text: string, words: string): MarkedPart[] {
	const marked = Array.from(text, () => false);
	const units = [...text];
	for (const word of words.split(/\s+/).filter(Boolean)) {
		for (let start = 0; start < units.length; start++) {
			const end = endOf(units, start, word);
			if (end === null) continue;
			marked.fill(true, start, end);
			break;
		}
	}
	const parts: MarkedPart[] = [];
	units.forEach((unit, index) => {
		const last = parts.at(-1);
		if (last && last.marked === marked[index]) last.text += unit;
		else parts.push({ text: unit, marked: marked[index] });
	});
	return parts;
}

/** Where `word` ends if it starts at `start` of `units` (regardless of case), else null. */
function endOf(units: readonly string[], start: number, word: string): number | null {
	let held = '';
	for (let end = start; end < units.length; end++) {
		held += units[end].toLocaleLowerCase();
		if (held === word) return end + 1;
		if (held.length >= word.length || !word.startsWith(held)) return null;
	}
	return null;
}

/** Whether every word of `query` stands in one of `texts`, regardless of case. */
export function matchesAllWords(
	query: string,
	texts: readonly (string | null | undefined)[]
): boolean {
	return matchesWords(
		texts.filter((text): text is string => !!text).join('\n'),
		searchWords(query)
	);
}

/**
 * `items` by name under their first letter, as `locale` sorts them. Letters the language files
 * as one (A, a and Ä in German; not Ä in Swedish, which comes after Z) share a group under the
 * plain one: sorting and grouping follow the same rule.
 */
export function byLetter<T extends { label: string }>(
	items: readonly T[],
	locale: string
): { letter: string; items: T[] }[] {
	const collator = new Intl.Collator(locale, { sensitivity: 'base' });
	// Space around a name counts for neither.
	const name = (item: T) => item.label.trim();
	const first = (item: T) => (Array.from(name(item))[0] ?? '').toLocaleUpperCase(locale);
	const groups: { letter: string; items: T[] }[] = [];
	for (const item of items.toSorted((a, b) => collator.compare(name(a), name(b)))) {
		const letter = first(item);
		const last = groups.at(-1);
		if (last && collator.compare(last.letter, letter) === 0) {
			last.items.push(item);
			// "A" before "Ä": the group is named by the plain letter.
			if (letter < last.letter) last.letter = letter;
		} else {
			groups.push({ letter, items: [item] });
		}
	}
	return groups;
}
