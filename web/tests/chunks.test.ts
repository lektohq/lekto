// How the build splits the app's code (`vite-chunks.js`).
//
// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-guards.md`.
import { describe, expect, it } from 'vitest';
import house from '@lucide/svelte/icons/house?url';
import { codeSplitting, ICON } from '../vite-chunks.js';

describe('the chunks of the build', () => {
	it('puts the icons the app imports in one chunk', () => {
		const icons = codeSplitting().groups.find((group) => group.name === 'icons');
		expect(house).toMatch(ICON);
		expect(icons?.test).toBe(ICON);
	});

	// The picker's 1,866 icons load when shown (`lib/icons/lucide.ts`).
	it('leaves the icons loaded on demand out', () => {
		const icons = codeSplitting().groups.find((group) => group.name === 'icons');
		expect(icons?.tags).toEqual(['$initial']);
	});
});
