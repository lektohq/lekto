/** The characters of a text as the API counts them for a limit (code points): an emoji is one,
 * where JavaScript's `length` counts two. */
export function characters(text: string): string[] {
	return Array.from(text);
}

/** `text` in at most `max` characters, the last one an ellipsis where it is longer; no emoji is
 * cut in half. */
export function shortened(text: string, max: number): string {
	const all = characters(text);
	return all.length > max ? `${all.slice(0, max - 1).join('')}…` : text;
}

/** Whether the API refuses `text` as longer than `max`. */
export function tooLong(text: string, max: number): boolean {
	return characters(text).length > max;
}
