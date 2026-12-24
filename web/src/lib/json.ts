/** Reading what has no type of its own: a step's output in the log, a preset, the data of a push.
 * What is of another kind reads as nothing, and so does a text of blanks only. */
export type Json = Record<string, unknown>;

export const object = (value: unknown): Json =>
	value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Json) : {};

export const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);

export const text = (value: unknown): string | null =>
	typeof value === 'string' && value.trim() !== '' ? value : null;

export const texts = (value: unknown): string[] =>
	list(value).filter((each): each is string => text(each) !== null);

export const finite = (value: unknown): number | null =>
	typeof value === 'number' && Number.isFinite(value) ? value : null;

/** A number, 0 where there is none. */
export const count = (value: unknown): number => finite(value) ?? 0;
