/** How a contact shows without a logo: its initials.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-masterdata.md`. */

/** Legal forms, left out of the initials: those the API compares names without (`x-legal-forms`
 * of the API, a test holds the two together). */
export const LEGAL_FORMS: ReadonlySet<string> = new Set([
	'ag',
	'bv',
	'co',
	'corp',
	'eg',
	'ek',
	'ev',
	'gbr',
	'ggmbh',
	'gmbh',
	'inc',
	'kg',
	'kgaa',
	'llc',
	'ltd',
	'mbh',
	'nv',
	'ohg',
	'partg',
	'plc',
	'sa',
	'sarl',
	'se',
	'ug'
]);

/** Up to two letters: of the first and the last word of the name, without legal forms and
 * abbreviations ("Praxis Dr. Berg": PB); one word gives one letter. */
export function initials(name: string): string {
	const all = name.split(/[\s&+/,()-]+/).filter((word) => /^[\p{L}\p{N}]/u.test(word));
	const words = all.filter(
		(word) => !LEGAL_FORMS.has(word.toLocaleLowerCase().replaceAll('.', '')) && !word.endsWith('.')
	);
	const kept = words.length > 0 ? words : all;
	if (kept.length === 0) return '?';
	const first = Array.from(kept[0])[0];
	const last = kept.length > 1 ? Array.from(kept[kept.length - 1])[0] : '';
	return (first + last).toLocaleUpperCase();
}
