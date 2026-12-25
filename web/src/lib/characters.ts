/** The characters of a text as the API counts them for a limit (code points): an emoji is one,
 * where JavaScript's `length` counts two. */
export function characters(text: string): string[] {
	return Array.from(text);
}

/** Whether the API refuses `text` as longer than `max`. */
export function tooLong(text: string, max: number): boolean {
	return characters(text).length > max;
}
