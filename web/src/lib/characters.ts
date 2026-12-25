/** The characters of a text as the API counts them for a limit (code points): an emoji is one,
 * where JavaScript's `length` counts two. */
export function characters(text: string): string[] {
	return Array.from(text);
}
