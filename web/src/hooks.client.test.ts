import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '#lib/api/problem.ts';
import { m } from '#lib/paraglide/messages.js';
import { problemOf } from '#lib/testing/api.ts';
import { handleError } from './hooks.client.ts';

const caught = (kind: 'unknown' | 'framework', error: unknown) =>
	handleError({ kind, error, event: {} } as Parameters<typeof handleError>[0]);

describe('handleError', () => {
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

	it('tells the error page the reason, and whether the device or Lekto is out of reach', () => {
		vi.spyOn(console, 'error').mockImplementation(() => {});
		const told = (error: unknown) => caught('unknown', error);
		// No answer at all: perhaps offline.
		expect(told(new TypeError('Failed to fetch'))).toEqual({
			message: m.error_network(),
			offline: true,
			unreachable: true
		});
		// A proxy's, Lekto itself is not there.
		expect(told(new ApiError(503, null, null))).toEqual({
			message: m.error_network(),
			offline: false,
			unreachable: true
		});
		const refused = new ApiError(500, problemOf(500, { detail: 'boom' }), null);
		expect(told(refused)).toEqual({ message: 'boom', offline: false, unreachable: false });
		expect(told(new TypeError('x is undefined'))).toEqual({
			message: m.error_fault(),
			offline: false,
			unreachable: false
		});
	});
});
