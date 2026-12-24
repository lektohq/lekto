/** How many areas the menu of a user without further rights has (`visibleSections`). */
export const SHORT_MENU = 6;

/**
 * Where the header has room for its search field and where only a magnifier, by width: on a
 * phone the magnifier; from md the field instead of the menu; from lg the menu takes the room
 * and the magnifier stands; from 2xl both (a menu of more than `SHORT_MENU` areas: from 1720 px).
 * The documents
 * page has a field of its own exactly where the header has none: on a phone in its search row
 * (`phone`), on a desktop by the title (`title`). The classes stand here whole.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
export function searchPlaces(areas: number): {
	field: string;
	icon: string;
	phone: string;
	title: string;
} {
	return areas > SHORT_MENU
		? {
				field: 'hidden w-64 md:flex lg:hidden min-[107.5rem]:flex min-[107.5rem]:w-80',
				icon: 'md:hidden lg:inline-flex min-[107.5rem]:hidden',
				phone: 'md:hidden',
				title: 'hidden lg:flex min-[107.5rem]:hidden'
			}
		: {
				field: 'hidden w-64 md:flex lg:hidden 2xl:flex 2xl:w-80',
				icon: 'md:hidden lg:inline-flex 2xl:hidden',
				phone: 'md:hidden',
				title: 'hidden lg:flex 2xl:hidden'
			};
}
