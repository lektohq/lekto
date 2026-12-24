import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { sortLabel, sortShort } from '#lib/listing.ts';
import { m } from '#lib/paraglide/messages.js';
import SortMenu from './SortMenu.svelte';
import { takeFromMenu } from '#lib/testing/layers.ts';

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
		await takeFromMenu(face, sortLabel('title'), 'menuitemradio');
		expect(onchange).toHaveBeenCalledWith('title');
	});
});
