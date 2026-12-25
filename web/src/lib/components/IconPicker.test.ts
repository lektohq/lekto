import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { CURATED, CURATED_NAMES } from '#lib/icons/curated.ts';
import { iconLabel } from '#lib/icons/labels.ts';
import { formatNumber } from '#lib/i18n.ts';
import { searchIcons } from '#lib/icons/search.ts';
import { m } from '#lib/paraglide/messages.js';
import { shownTooltip, tooltipOf } from '#lib/testing/tooltip.ts';
import IconPicker from './IconPicker.svelte';

/** The tile of the icon `name`, by its name. */
function tile(name: string): HTMLElement {
	return screen.getByRole('button', { name: iconLabel(name) });
}

describe('IconPicker', () => {
	it('offers the icons by area and takes one', async () => {
		const user = userEvent.setup();
		render(IconPicker, { id: 'icon', value: null });
		expect(screen.getByText(m.icon_none())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.icon_choose() }));
		// The panel loads when the picker opens.
		expect(await screen.findByRole('region', { name: m.icon_area_money() })).toBeTruthy();
		expect(screen.getAllByRole('button', { pressed: false }).length).toBeGreaterThanOrEqual(170);
		await user.click(tile('piggy-bank'));
		expect(screen.getByText('piggy-bank')).toBeTruthy();
		// Closed again; the icon is drawn once it is loaded.
		expect(screen.queryByRole('region', { name: m.icon_area_money() })).toBeNull();
		await waitFor(() => expect(document.querySelector('svg.lucide-piggy-bank')).not.toBeNull());
	});

	it('names an icon by the app tooltip, one for the whole grid, never a native title', async () => {
		const user = userEvent.setup();
		render(IconPicker, { id: 'icon', value: null });
		await user.click(screen.getByRole('button', { name: m.icon_choose() }));
		await screen.findByRole('region', { name: m.icon_area_money() });
		const piggy = tile('piggy-bank');
		expect(piggy.hasAttribute('title')).toBe(false);
		expect(await tooltipOf(user, piggy)).toBe('piggy-bank');
		await user.hover(tile('wallet'));
		await waitFor(() => expect(shownTooltip()).toBe('wallet'));
		expect(document.querySelectorAll('[data-slot="tooltip-content"]')).toHaveLength(1);
	});

	it('searches every icon and removes the chosen one', async () => {
		const user = userEvent.setup();
		render(IconPicker, { id: 'icon', value: 'house' });
		await user.click(screen.getByRole('button', { name: m.icon_choose() }));
		await user.type(await screen.findByRole('searchbox'), 'rocket');
		expect(screen.queryByRole('region')).toBeNull();
		expect(tile('rocket')).toBeTruthy();
		await user.clear(screen.getByRole('searchbox'));
		await user.type(screen.getByRole('searchbox'), 'zzzz');
		expect(screen.getByText(m.icon_search_none())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.icon_done() }));
		await user.click(screen.getByRole('button', { name: m.icon_remove() }));
		expect(screen.getByText(m.icon_none())).toBeTruthy();
	});

	it('says how many more a search finds than it shows', async () => {
		const user = userEvent.setup();
		render(IconPicker, { id: 'icon', value: null });
		await user.click(screen.getByRole('button', { name: m.icon_choose() }));
		const search = await screen.findByLabelText(m.icon_search());
		await fireEvent.input(search, { target: { value: 'a' } });
		const { names, total } = searchIcons('a');
		expect(total).toBeGreaterThan(names.length);
		expect(
			screen.getByText(m.icon_search_more({ count: formatNumber(total - names.length) }))
		).toBeTruthy();
		await fireEvent.input(search, { target: { value: 'piggy-bank' } });
		expect(screen.queryByText(m.icon_search_more({ count: '0' }))).toBeNull();
		expect(tile('piggy-bank')).toBeTruthy();
	});

	it('is one tab stop whose arrows move by rows, Enter choosing', async () => {
		// Six tiles to a row, each grid 1000 px below the one before; laid out once, when first
		// asked.
		const boxes = new WeakMap<Element, DOMRect>();
		vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (
			this: HTMLElement
		) {
			if (!boxes.has(this)) {
				const grids = new Set(
					[...document.querySelectorAll('[data-icon-tile]')].map((tile) => tile.parentElement)
				);
				[...grids].forEach((grid, row) =>
					[...(grid?.children ?? [])].forEach((tile, index) =>
						boxes.set(tile, {
							top: row * 1000 + Math.floor(index / 6) * 44,
							left: (index % 6) * 44,
							width: 40,
							height: 40
						} as DOMRect)
					)
				);
			}
			return boxes.get(this) ?? ({ top: 0, left: 0, width: 0, height: 0 } as DOMRect);
		});
		const user = userEvent.setup();
		render(IconPicker, { id: 'icon', value: 'files' });
		await user.click(screen.getByRole('button', { name: m.icon_choose() }));
		await screen.findByRole('searchbox');
		const chosen = tile('files');
		const tiles = [...document.querySelectorAll<HTMLElement>('[data-icon-tile]')];
		expect(tiles.filter((tile) => tile.tabIndex === 0)).toEqual([chosen]);
		await user.click(screen.getByRole('searchbox'));
		await user.tab();
		expect(document.activeElement).toBe(chosen);
		const at = (name: string) =>
			expect(document.activeElement?.getAttribute('aria-label')).toBe(iconLabel(name));
		await user.keyboard('{ArrowRight}');
		at(CURATED[0].icons[2]);
		await user.keyboard('{ArrowDown}');
		at(CURATED[0].icons[8]);
		await user.keyboard('{End}');
		at(CURATED[0].icons[11]);
		await user.keyboard('{Home}');
		at(CURATED[0].icons[6]);
		await user.keyboard('{ArrowLeft}');
		at(CURATED[0].icons[5]);
		await user.keyboard('{Control>}{End}{/Control}');
		at(CURATED_NAMES[CURATED_NAMES.length - 1]);
		// The tab stop follows; Tab leaves the tiles.
		expect(tiles.filter((tile) => tile.tabIndex === 0)).toEqual([document.activeElement]);
		await user.tab();
		expect(document.activeElement?.hasAttribute('data-icon-tile')).toBe(false);
		await user.tab({ shift: true });
		at(CURATED_NAMES[CURATED_NAMES.length - 1]);
		// Enter chooses, closes and gives the focus back to the button.
		await user.keyboard('{Control>}{Home}{/Control}{Enter}');
		expect(screen.getByText(CURATED_NAMES[0])).toBeTruthy();
		expect(document.activeElement).toBe(screen.getByRole('button', { name: m.icon_choose() }));
	});

	it('marks an unknown name with a stand-in', async () => {
		render(IconPicker, { id: 'icon', value: 'gone-icon' });
		await waitFor(() => expect(document.querySelector('[data-unknown-icon]')).not.toBeNull());
	});
});
