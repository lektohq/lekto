import { render, screen, within } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { sortLabel, sortShort } from '#lib/listing.ts';
import { m } from '#lib/paraglide/messages.js';
import SortMenu from './SortMenu.svelte';
import { openMenu } from '#lib/testing/layers.ts';

const OPTIONS = (['-document_date', 'document_date', 'title'] as const).map((value) => ({
	value,
	label: sortLabel(value)
}));

describe('SortMenu', () => {
	it('says by what and which way it sorts, and lists every sort to choose', async () => {
		const onchange = vi.fn();
		render(SortMenu, {
			options: OPTIONS,
			value: '-document_date',
			short: sortShort('-document_date'),
			onchange
		});
		const face = screen.getByRole('button', {
			name: m.sort_current({ label: sortLabel('-document_date') })
		});
		expect(face.textContent).toContain(m.sort_short_document_date());
		const menu = within(await openMenu(face));
		const current = menu.getByRole('menuitemradio', { checked: true });
		expect(current.textContent?.trim()).toBe(sortLabel('-document_date'));
		await userEvent.click(menu.getByRole('menuitemradio', { name: sortLabel('title') }));
		expect(onchange).toHaveBeenCalledWith('title');
	});

	it.each([
		['-document_date', 'down'],
		['document_date', 'up']
	] as const)('points for %s its arrow %s', (value, way) => {
		render(SortMenu, { options: OPTIONS, value, short: sortShort(value), onchange: vi.fn() });
		const face = screen.getByRole('button');
		const arrows = ['down', 'up'].filter((one) => face.querySelector(`.lucide-arrow-${one}`));
		expect(arrows).toEqual([way]);
	});
});
