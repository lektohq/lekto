import { describe, expect, it } from 'vitest';
import { searchPlaces, SHORT_MENU } from './header-search.ts';
import { SECTIONS, visibleSections } from './sections.ts';

describe('the place of the search in the header', () => {
	it('follows the length of the menu, not the role', () => {
		const user = visibleSections(() => false).length;
		const maintainer = visibleSections((access) => access === 'master_data').length;
		expect(user).toBe(SHORT_MENU);
		expect(maintainer).toBeGreaterThan(SHORT_MENU);
		expect(searchPlaces(maintainer)).toEqual(searchPlaces(SECTIONS.length));
		expect(searchPlaces(maintainer)).not.toEqual(searchPlaces(user));
	});
});
