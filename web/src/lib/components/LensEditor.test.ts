import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fakeApi, recording, type Sent, noContent, problem } from '#lib/testing/api.ts';
import { lensOf, listedOf } from '#lib/testing/documents.ts';
import { isOff } from '#lib/testing/greyed.ts';
import type { Lens } from '#lib/lenses.ts';
import { m } from '#lib/paraglide/messages.js';
import { LAYOUT_LABELS, LAYOUTS, SORTABLE_TYPES } from '#lib/listing.ts';
import { choose, optionsOf } from '#lib/testing/select.ts';
import openapi from '../../../openapi.json';
import LensEditor, { type LensDraft } from './LensEditor.svelte';
import { lookupOf } from '#lib/testing/master-data.ts';

const TODAY = '2026-10-20';

const lookup = lookupOf({
	contacts: [],
	documentTypes: [],
	tags: [{ id: 't1', name: 'zu bezahlen', path: ['zu bezahlen'], scope: 'document' }],
	fields: [
		{ id: 'due', name: 'Fällig am', data_type: 'date' },
		{ id: 'total', name: 'Betrag', data_type: 'amount' },
		{ id: 'note', name: 'Notiz', data_type: 'text' }
	],
	spaces: [],
	users: []
});

const draft: LensDraft = {
	filter: { tag_ids: ['t1'], document_period: 'last_12_months', hidden: 'false' },
	conditionsRef: null,
	ready: true,
	unreadable: false,
	query: null,
	sort: null,
	sortField: null,
	layout: 'list'
};

const LENS = lensOf({ filter: { tag_ids: ['t1'] }, card_field_ids: ['total'] });
const CONDITIONS = { all: [], not: false };

const requests: Sent[] = [];

function api() {
	const saved = (_request: Request, body: unknown) => {
		const sent = body as Partial<Lens>;
		return lensOf({ ...LENS, ...sent, filter: { ...LENS.filter, ...sent.filter } });
	};
	vi.stubGlobal(
		'fetch',
		fakeApi(
			recording(
				{
					'POST /api/v1/lenses': async (request) => saved(request, await request.clone().json()),
					'PATCH /api/v1/lenses/l1': async (request) =>
						saved(request, await request.clone().json()),
					// The conditions the draft names: gone, or those of the page.
					'GET /api/v1/documents/conditions/old': () => problem(422),
					'GET /api/v1/documents/conditions/page': () => ({
						ref: 'page',
						conditions: CONDITIONS
					}),
					'DELETE /api/v1/lenses/l1': () => noContent()
				},
				requests
			)
		)
	);
}

function editor(initial: Lens | null = null, kept: LensDraft = draft) {
	const onsaved = vi.fn();
	const ondeleted = vi.fn();
	const { rerender } = render(LensEditor, {
		open: true,
		initial,
		draft: kept,
		lookup,
		today: TODAY,
		onsaved,
		ondeleted
	});
	return { onsaved, ondeleted, rerender };
}

afterEach(() => {
	requests.length = 0;
});

describe('the lens editor', () => {
	it('makes a new lens from the filters of the page, a moving period as such', async () => {
		api();
		const user = userEvent.setup();
		const { onsaved } = editor();
		const dialog = screen.getByRole('dialog');
		expect(within(dialog).getByText(/12/)).toBeTruthy();
		expect(within(dialog).getByText('zu bezahlen')).toBeTruthy();
		await user.type(within(dialog).getByLabelText(m.lens_name()), 'Zu bezahlen');
		// Grouping by deadline needs a deadline.
		const byDue = within(dialog).getByRole('button', { name: m.lens_grouping_due() });
		expect((byDue as HTMLButtonElement).disabled).toBe(true);
		expect(within(dialog).getByText(m.lens_grouping_due_hint())).toBeTruthy();
		await choose(user, within(dialog).getByLabelText(m.lens_due()), 'due');
		expect(within(dialog).queryByText(m.lens_grouping_due_hint())).toBeNull();
		await user.click(byDue);
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(requests[0]).toMatchObject({
			method: 'POST',
			path: '/api/v1/lenses',
			body: {
				name: 'Zu bezahlen',
				filter: draft.filter,
				grouping: 'due',
				due_field_id: 'due',
				layout: 'list',
				sort: null
			}
		});
		expect(onsaved.mock.calls[0][1]).toBe(true);
	});

	it('keeps what is typed while the conditions of the page are read, and saves both', async () => {
		api();
		const user = userEvent.setup();
		const reading = { ...draft, conditionsRef: 'page', ready: false };
		const { onsaved, rerender } = editor(null, reading);
		const dialog = screen.getByRole('dialog');
		const name = within(dialog).getByLabelText(m.lens_name()) as HTMLInputElement;
		await user.type(name, 'Zu bezahlen');
		await user.click(within(dialog).getByRole('button', { name: LAYOUT_LABELS.stream() }));
		const filter = { ...draft.filter, conditions: CONDITIONS };
		await rerender({ draft: { ...reading, filter, ready: true } });
		expect(name.value).toBe('Zu bezahlen');
		await user.click(within(dialog).getByRole('button', { name: m.create() }));
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(requests.find(({ method }) => method === 'POST')?.body).toMatchObject({
			name: 'Zu bezahlen',
			layout: 'stream',
			filter
		});
	});

	it('offers a sort by a field of each type a list sorts by, and no other', async () => {
		api();
		const types = (
			openapi as unknown as { components: { schemas: { FieldType: { enum: string[] } } } }
		).components.schemas.FieldType.enum;
		render(LensEditor, {
			open: true,
			initial: null,
			draft,
			lookup: lookupOf({
				fields: types.map((data_type) => ({ id: data_type, name: data_type, data_type }))
			} as Parameters<typeof lookupOf>[0]),
			today: TODAY,
			onsaved: vi.fn(),
			ondeleted: vi.fn()
		});
		const dialog = screen.getByRole('dialog');
		const offered = (await optionsOf(within(dialog).getByLabelText(m.lens_sort())))
			.map((option) => option.value)
			.filter((value) => value.includes(':'));
		expect(offered.sort()).toEqual(
			SORTABLE_TYPES.flatMap((type) => [`-field:${type}`, `field:${type}`]).sort()
		);
		for (const layout of LAYOUTS) {
			expect(within(dialog).getByRole('button', { name: LAYOUT_LABELS[layout]() })).toBeTruthy();
		}
	});

	it('offers the sort by relevance for words alone, and none by a field then', async () => {
		const { rerender } = editor();
		const offered = async () =>
			(await optionsOf(screen.getByLabelText(m.lens_sort()))).map((option) => option.value);
		const without = await offered();
		expect(without).toContain('field:due');
		expect(without).not.toContain('relevance');
		await rerender({ draft: { ...draft, query: 'Strom' } });
		const words = await offered();
		expect(words).toContain('relevance');
		expect(words).not.toContain('field:due');
	});

	it('lets the grouping by the deadline go with the deadline', async () => {
		api();
		const user = userEvent.setup();
		const { onsaved } = editor(lensOf({ due_field_id: 'due', grouping: 'due' }));
		await choose(user, screen.getByLabelText(m.lens_due()), m.lens_due_none());
		await user.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(requests[0].body).toMatchObject({ due_field_id: null, grouping: 'none' });
	});

	it('takes three card fields and no more, and lets one go', async () => {
		api();
		const user = userEvent.setup();
		const { onsaved } = editor(lensOf({ card_field_ids: ['total', 'due', 'note'] }));
		const add = () => screen.queryByLabelText(m.lens_field_add());
		expect(add()).toBeNull();
		await user.click(screen.getByRole('button', { name: m.lens_field_remove({ name: 'Betrag' }) }));
		expect(add()).not.toBeNull();
		await user.click(screen.getByRole('button', { name: m.save() }));
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(requests[0].body).toMatchObject({ card_field_ids: ['due', 'note'] });
	});

	it('changes a lens: a sort by a field, card fields added and moved', async () => {
		api();
		const user = userEvent.setup();
		const { onsaved } = editor(LENS);
		const dialog = screen.getByRole('dialog');
		await choose(user, within(dialog).getByLabelText(m.lens_sort()), 'field:due');
		await choose(user, within(dialog).getByLabelText(m.lens_field_add()), 'due');
		await user.click(
			within(dialog).getByRole('button', { name: m.order_up({ name: 'Fällig am' }) })
		);
		await user.click(within(dialog).getByRole('button', { name: m.save() }));
		await waitFor(() => expect(onsaved).toHaveBeenCalled());
		expect(requests[0]).toMatchObject({
			method: 'PATCH',
			path: '/api/v1/lenses/l1',
			body: { sort: 'field', sort_field_id: 'due', card_field_ids: ['due', 'total'] }
		});
		expect(requests[0].body).not.toHaveProperty('filter');
	});

	it('shows the preview as a picture no key reaches', () => {
		render(LensEditor, {
			open: true,
			initial: null,
			draft,
			lookup,
			today: TODAY,
			sample: listedOf({ title: 'Stromrechnung' }),
			onsaved: vi.fn(),
			ondeleted: vi.fn()
		});
		// The card is a link to its document: inside `inert` it takes neither pointer nor focus.
		const card = screen.getByText('Stromrechnung').closest('a');
		expect(card).not.toBeNull();
		expect(card?.closest('[inert]')).not.toBeNull();
	});

	it('deletes a lens after asking', async () => {
		api();
		const user = userEvent.setup();
		const { ondeleted } = editor(LENS);
		await user.click(screen.getByRole('button', { name: m.lens_delete({ name: 'Zu bezahlen' }) }));
		await user.click(await screen.findByRole('button', { name: m.delete_title() }));
		await waitFor(() => expect(ondeleted).toHaveBeenCalledWith('l1'));
		expect(requests.at(-1)).toMatchObject({ method: 'DELETE', path: '/api/v1/lenses/l1' });
	});

	it('cannot make a lens of conditions it cannot read, and says why', async () => {
		api();
		const user = userEvent.setup();
		editor(null, { ...draft, conditionsRef: 'old', ready: false, unreadable: true });
		const dialog = screen.getByRole('dialog');
		await user.type(within(dialog).getByLabelText(m.lens_name()), 'Zu bezahlen');
		expect(within(dialog).getByText(m.lens_conditions_unreadable())).toBeTruthy();
		expect(isOff(within(dialog).getByRole('button', { name: m.create() }))).toBe(true);
	});
});
