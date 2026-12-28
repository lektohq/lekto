import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { asComponent, nodesOf, product, treeOf } from '../../tests/sources.ts';
import { viaToken } from './via-token.ts';

// DESIGN.md, Names of people: the token a person decided through stands after their name, the
// same way everywhere; every file that has it (`via_token` from the API, or a confirmation or an
// actor of the log, which carry it) names who acted through `viaToken`.

/** What hands a reader the token: the API's field, and the log's readers that carry it. */
const CARRIERS = /via_token|\b(?:confirmationOf|actorOf)\(/;
/** What names a person, or whoever settled something in the inbox. */
const NAMES = /^(?:person|userLabel|userName|m\.inbox_by_\w+)\(/;

/** The persons a source names without `viaToken`, as it writes them. */
function withoutToken(source: string): string[] {
	const calls = nodesOf(treeOf(source), ({ type }) => type === 'CallExpression').map((node) => {
		const [start, end] = [node.start as number, node.end as number];
		return { start, end, written: source.slice(start, end) };
	});
	const through = calls.filter(({ written }) => written.startsWith('viaToken('));
	return calls
		.filter(({ written }) => NAMES.test(written))
		.filter(({ start }) => !through.some((call) => call.start < start && start < call.end))
		.map(({ written }) => written);
}

describe('via token', () => {
	it('puts the token after the name', () => {
		expect(viaToken('John', 'Claude')).toBe(m.by_token({ name: 'John', token: 'Claude' }));
		expect(viaToken('John', null)).toBe('John');
		expect(viaToken('John', undefined)).toBe('John');
	});

	it('is named through viaToken at each place a reader of it names who acted', () => {
		const sample = asComponent(
			'const named = viaToken(user ? userLabel(user) : m.inbox_by_unknown(), done.via_token);'
		);
		expect(withoutToken(sample)).toEqual([]);
		expect(withoutToken(sample.replace('viaToken', 'String'))).toEqual([
			'userLabel(user)',
			'm.inbox_by_unknown()'
		]);

		const readers = Object.entries(product).filter(([, source]) => CARRIERS.test(source));
		expect(readers.map(([path]) => path)).toEqual(
			expect.arrayContaining([
				'/src/lib/components/InboxRow.svelte',
				'/src/lib/components/document/StepEntries.svelte',
				'/src/lib/run-summary.ts',
				'/src/lib/step-summary.ts'
			])
		);
		const others = readers
			.map(([path, source]) => [
				path,
				withoutToken(path.endsWith('.ts') ? asComponent(source) : source)
			])
			.filter(([, names]) => names.length > 0);
		// Who did not act: the holder of a space, those who would not see the document there, and
		// the persons it names.
		expect(Object.fromEntries(others)).toEqual({
			'/src/lib/run-summary.ts': ['userLabel(holder)', 'person(id, lookup)'],
			'/src/lib/step-summary.ts': ['person(object(item).user_id, lookup)', 'person(id, lookup)']
		});
	});
});
