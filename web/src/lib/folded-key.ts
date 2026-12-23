/**
 * A name as a key of ASCII letters and digits: what templates write a field as
 * (`preset-drafts.ts`) and what a preset's file is called (`presets.ts`). As the core keys a
 * field's name (`template_key` in `core/domain/fields.py`), a test of each side reads the cases
 * of `template-key-cases.json`.
 */

/**
 * The words of `name`, joined by `joiner`: compatibility forms unified (NFKC), lower case
 * (independent of the browser's language), umlauts and `ß` written out, other accents dropped;
 * everything else separates words. Empty without a letter or digit. Not covered: a combining
 * mark beyond U+0300 to U+036F between two Latin letters, which the core treats by its class.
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
		.replace(/[\u0300-\u036f]/g, '')
		.split(/[^a-z0-9]+/)
		.filter(Boolean)
		.join(joiner);
}
