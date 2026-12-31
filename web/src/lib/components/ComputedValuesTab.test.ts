import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { settled } from '#lib/testing/time.ts';
import ComputedValuesTab from './ComputedValuesTab.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const total = fieldOf({ id: 'f1', name: 'Total' });
const tab = (field = total) => ({ field, valued: 1, applies: 2 });
const refused = () => problem(500, { detail: 'boom' });

describe('the values a template field computed', () => {
	it('opens the document clicked in the Beam, among those of the latest values', async () => {
		const computed = (document_id: string, title: string) => ({
			document_id,
			title,
			document_date: null,
			value: '4711',
			computed_at: '2026-10-12T10:00:00Z',
			cause: 'template',
			changed: [],
			source: null,
			empty: null
		});
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/fields': () => [],
				'GET /api/v1/fields/f1/computed': () => ({
					latest: [computed('d1', 'Rechnung Oktober'), computed('d2', 'Rechnung September')]
				})
			})
		);
		render(ComputedValuesTab, tab());
		await userEvent.click(
			await screen.findByRole('button', {
				name: m.beam_open_named({ title: 'Rechnung September' })
			})
		);
		expect(vi.mocked(goto).mock.lastCall?.[1]).toMatchObject({
			state: { beam: { ids: ['d1', 'd2'], index: 1, from: 'Total' } }
		});
	});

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
