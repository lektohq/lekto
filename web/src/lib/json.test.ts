import { describe, expect, it } from 'vitest';
import { count, finite, list, object, text, texts } from './json.ts';

describe('reading JSON without a type', () => {
	it('takes what is of the kind and reads the rest as nothing', () => {
		expect(object({ a: 1 })).toEqual({ a: 1 });
		for (const other of [null, undefined, 'x', 3, [1]]) expect(object(other)).toEqual({});
		expect(list([1, 'x'])).toEqual([1, 'x']);
		expect(list({ length: 1 })).toEqual([]);
		expect(texts(['a', 1, null, ' ', 'b'])).toEqual(['a', 'b']);
		expect([finite(3), finite(0), finite(NaN), finite('3')]).toEqual([3, 0, null, null]);
		expect([count(3), count(Infinity), count(null)]).toEqual([3, 0, 0]);
	});

	it('reads a text of blanks only as none', () => {
		expect([text('a b'), text(''), text('  '), text(7)]).toEqual(['a b', null, null, null]);
	});
});
