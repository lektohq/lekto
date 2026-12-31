import { describe, expect, it } from 'vitest';
import { laneTone } from './tones.ts';

describe('the tone of a lane', () => {
	it('is its own, and that of what still runs for a document without one', () => {
		for (const lane of ['green', 'yellow', 'red'] as const) expect(laneTone(lane)).toBe(lane);
		expect(laneTone(null)).toBe('running');
	});
});
