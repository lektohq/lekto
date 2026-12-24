/** The attributes whose value a user reads or hears: `no-raw-text.test.ts` finds a raw text in
 * them, the spec of the texts in the browser (`e2e/texts.spec.ts`) what is no text. */
export const READ_ATTRIBUTES = [
	'alt',
	'title',
	'placeholder',
	'aria-label',
	'aria-description',
	'aria-valuetext',
	'aria-roledescription',
	'aria-placeholder'
];
