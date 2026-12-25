import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { calls, fakeApi } from '#lib/testing/api.ts';
import { documentOf } from '#lib/testing/documents.ts';
import { m } from '#lib/paraglide/messages.js';
import type { Separation } from '#lib/separation.ts';
import SeparationDetails from './SeparationDetails.svelte';

function looked(splitOff: string[]): Extract<Separation, { kind: 'looked' }> {
	return {
		kind: 'looked',
		pages: 4,
		sheets: [3],
		separators: ['PATCH T'],
		codes: [],
		parts: 2,
		version: 2,
		splitOff
	};
}

describe('SeparationDetails', () => {
	it('asks the parts once, not again for the same parts read anew', async () => {
		const api = fakeApi({
			'GET /api/v1/documents/doc-9': () => documentOf({ id: 'doc-9', title: 'Zweiter Teil' })
		});
		vi.stubGlobal('fetch', api);
		const shown = render(SeparationDetails, { separation: looked(['doc-9']) });
		expect(await screen.findByText('Zweiter Teil')).toBeTruthy();
		// The log read anew gives the same parts in a new list.
		await shown.rerender({ separation: looked(['doc-9']) });
		expect(screen.getByText('Zweiter Teil')).toBeTruthy();
		expect(calls(api)).toEqual(['GET /api/v1/documents/doc-9']);
	});

	it('counts one page in the singular, of a document and of a stack of one sheet', async () => {
		const one = { ...looked([]), pages: 1, sheets: [], parts: 1, version: null };
		const shown = render(SeparationDetails, { separation: one });
		expect(screen.getByText(m.details_separate_as_it_came_one())).toBeTruthy();
		await shown.rerender({ separation: { ...one, sheets: [1], parts: 0 } });
		expect(screen.getByText(m.details_separate_only_sheets_one())).toBeTruthy();
	});
});
