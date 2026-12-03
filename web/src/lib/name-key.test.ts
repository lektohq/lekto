import { describe, expect, it } from 'vitest';
import { nameKey } from '#lib/name-key.ts';

describe('nameKey', () => {
	it('compares names regardless of case and surrounding spaces', () => {
		expect(nameKey('  Muster Bäckerei ')).toBe(nameKey('muster bäckerei'));
		expect(nameKey('MUSTER BÄCKEREI')).toBe(nameKey('Muster Bäckerei'));
		expect(nameKey('Muster Bäckerei')).not.toBe(nameKey('Muster Backerei'));
		expect(nameKey('Muster  Bäckerei')).not.toBe(nameKey('Muster Bäckerei'));
	});
});
