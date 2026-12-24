/**
 * A name as a key of ASCII letters and digits: what templates write a field as
 * (`preset-drafts.ts`) and what a preset's file is called (`presets.ts`). As the core keys a
 * field's name (`template_key` in `core/domain/fields.py`), a test of each side reads the cases
 * of `template-key-cases.json`.
 */

/** Whether `char`, decomposed, is a combining mark as the core asks, by a combining class of its
 * own: normalising orders such marks by their class. U+0345, which has the highest, is no mark
 * there but a letter (folding makes it an iota). */
function combines(char: string): boolean {
	const behind = `\u0345${char}`;
	return behind.normalize('NFD') !== behind;
}

/**
 * The words of `name`, joined by `joiner`: compatibility forms unified (NFKC), lower case
 * (independent of the browser's language), umlauts and `ß` written out, other accents dropped;
 * everything else separates words. Empty without a letter or digit.
 */
export function foldedKey(name: string, joiner: string): string {
	return name
		.normalize('NFKC')
		.toLowerCase()
		.replaceAll('ä', 'ae')
		.replaceAll('ö', 'oe')
		.replaceAll('ü', 'ue')
		.replaceAll('ß', 'ss')
		.normalize('NFKD')
		.replace(/\P{ASCII}/gu, (char) => (combines(char) ? '' : char))
		.split(/[^a-z0-9]+/)
		.filter(Boolean)
		.join(joiner);
}
