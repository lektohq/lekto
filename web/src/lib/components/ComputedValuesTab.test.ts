import { render, screen, waitFor } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { settled } from '#lib/testing/time.ts';
import ComputedValuesTab from './ComputedValuesTab.svelte';

const total = fieldOf({ id: 'f1', name: 'Total' });
const tab = (field = total) => ({ field, valued: 1, applies: 2 });
const refused = () => problem(500, { detail: 'boom' });

describe('the values a template field computed', () => {
	it('says why they could not be read', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({ 'GET /api/v1/fields': () => [], 'GET /api/v1/fields/f1/computed': refused })
		);
		render(ComputedValuesTab, tab());
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
	});

	it('says nothing of a field it has moved on from', async () => {
		const before = held();
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/fields': () => [],
				'GET /api/v1/fields/f1/computed': before.route,
				'GET /api/v1/fields/f2/computed': () => ({ latest: [] })
			})
		);
		const { rerender } = render(ComputedValuesTab, tab());
		await waitFor(() => expect(before.asked).toBe(1));
		await rerender(tab(fieldOf({ id: 'f2', name: 'Net' })));
		before.answer(refused());
		await settled();
		expect(screen.queryByRole('alert')).toBeNull();
	});
});
