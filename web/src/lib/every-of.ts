/**
 * A list of every member of the union `T`, in the order given. One that leaves a member out does
 * not compile, so a value the API gains is missing nowhere without a word:
 *
 *     const UNITS = everyOf<Unit>()(['days', 'weeks', 'months', 'years']);
 */
export function everyOf<T extends string>() {
	return <const L extends readonly T[]>(
		list: [Exclude<T, L[number]>] extends [never] ? L : { missing: Exclude<T, L[number]> }
	): readonly T[] => list as unknown as readonly T[];
}
