import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '#lib/api/problem.ts';
import { handleError } from './hooks.client.ts';

const caught = (kind: 'unknown' | 'framework', error: unknown) =>
	handleError({ kind, error, event: {} } as Parameters<typeof handleError>[0]);

describe('handleError', () => {
	afterEach(() => vi.restoreAllMocks());

	it('puts a fault in the code into the console, for the end-to-end specs', () => {
		const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
		const fault = new TypeError("Cannot read properties of undefined (reading 'year')");
		caught('unknown', fault);
		expect(logged).toHaveBeenCalledWith(fault);
	});

	it('keeps an answer of the API, a missing connection and a missing page out of it', () => {
		const logged = vi.spyOn(console, 'error').mockImplementation(() => {});
		caught('unknown', new ApiError(503, null, null));
		caught('unknown', new TypeError('Failed to fetch'));
		caught('framework', new Error('Not found: /ui/nowhere'));
		expect(logged).not.toHaveBeenCalled();
	});
});
