/**
 * Values written as chips (a contact's other spellings): what typing or pasting adds.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-documents.md`.
 */
import { tooLong } from '#lib/characters.ts';
import { nameKey } from '#lib/name-key.ts';

/** What a chip field takes, as the API does: the length of one value, the number of values. */
export interface ChipLimits {
	maxlength: number;
	max: number;
}

/** `values` with the lines of `text` after them: trimmed, empty lines and values there already
 * (the same name, `nameKey`) left out. A line longer than `maxlength`, or beyond `max` values,
 * is not added but comes back in `left` (joined by spaces). */
export function addChips(
	values: readonly string[],
	text: string,
	{ maxlength, max }: ChipLimits
): { values: string[]; left: string } {
	const next = [...values];
	const left: string[] = [];
	for (const line of text.split('\n')) {
		const value = line.trim();
		const known = next.some((other) => nameKey(other) === nameKey(value));
		if (value === '' || known) continue;
		if (tooLong(value, maxlength) || next.length >= max) left.push(value);
		else next.push(value);
	}
	return { values: next, left: left.join(' ') };
}
