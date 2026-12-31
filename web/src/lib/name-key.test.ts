import { describe, expect, it } from 'vitest';
import { addChips } from '#lib/chips.ts';
import { nameKey } from '#lib/name-key.ts';
import { creatable } from '#lib/tag-create.ts';
import { tagOf } from '#lib/testing/master-data.ts';

const LIMITS = { maxlength: 200, max: 100 };

describe('nameKey', () => {
	it('compares names regardless of case and surrounding spaces', () => {
		expect(nameKey('  Muster Bäckerei ')).toBe(nameKey('muster bäckerei'));
		expect(nameKey('MUSTER BÄCKEREI')).toBe(nameKey('Muster Bäckerei'));
		expect(nameKey('Muster Bäckerei')).not.toBe(nameKey('Muster Backerei'));
		expect(nameKey('Muster  Bäckerei')).not.toBe(nameKey('Muster Bäckerei'));
	});

	// The API compares by `strip().casefold()`: "ß" and "ss" are one, as are other letters
	// lower case alone keeps apart.
	it('folds what Python’s casefold folds beyond lower case', () => {
		expect(nameKey('MUSTER STRASSENBAU')).toBe(nameKey('Muster Straßenbau'));
		expect(nameKey('MUSTER STRAẞENBAU')).toBe(nameKey('muster strassenbau'));
		expect(nameKey('Muster Ofﬁce')).toBe(nameKey('Muster Office'));
		expect(nameKey('ΜΟΥΣΤΕΡ ΟΔΟΣ')).toBe(nameKey('μουστερ οδοσ'));
		expect(nameKey('Muster Straßenbau')).toBe('muster strassenbau');
		// A search by the start of a name: its last letter stands within the name.
		expect(nameKey('ΟΔΟΣΤΡΩΜΑ')).toContain(nameKey('ΟΔΟΣ'));
	});

	it('takes a name made from the offer as the one made, not as one to make again', () => {
		const tags = [tagOf({ id: 't1', name: 'Muster Straßenbau' })];
		expect(creatable(tags, 'document', 'MUSTER STRASSENBAU')).toBe(false);
		expect(addChips(['Muster Straßenbau'], 'muster strassenbau', LIMITS).values).toEqual([
			'Muster Straßenbau'
		]);
	});
});
