import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { events } from '#lib/events.svelte.ts';
import {
	type Route,
	type Routes,
	calls,
	fakeApi,
	problem,
	held,
	inTurn,
	sentTo
} from '#lib/testing/api.ts';
import type { components } from '#lib/api/schema.ts';
import { m } from '#lib/paraglide/messages.js';
import { formatDate } from '#lib/i18n.ts';
import { kindLabel } from '#lib/identifiers.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { listedOf } from '#lib/testing/documents.ts';
import { isOff } from '#lib/testing/greyed.ts';
import RelationsCard from './RelationsCard.svelte';
import { streamEvents } from '#lib/testing/events.ts';
import { settled, turn } from '#lib/testing/time.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

type Relations = components['schemas']['RelationsOut'];

const other = (id: string, title: string) => ({
	id,
	title,
	document_type_id: null,
	contact_id: null,
	document_date: '2026-06-04',
	in_trash: false,
	hidden: false
});

const suggested: Relations = {
	refers_to: [],
	referred_by: [],
	suggested: [
		{
			document: other('invoice', 'Rechnung 4711'),
			origin: 'lekto',
			state: 'suggested',
			evidence: { kind: 'fact', fact_kind: 'invoice_number', value: '4711' },
			created_at: '2026-07-20T10:00:00Z',
			decided_at: null,
			changeable: true
		}
	],
	editable: true
};

const accepted: Relations = {
	...suggested,
	suggested: [],
	refers_to: [{ ...suggested.suggested[0], state: 'set', decided_at: '2026-07-21T10:00:00Z' }]
};

/** A relation with a document hidden or in the trash dims its icon alone; its text stays full. */
function expectIconDimmed(container: HTMLElement) {
	const dimmed = [...container.querySelectorAll('.opacity-60')];
	expect(dimmed.map((element) => element.tagName.toLowerCase())).toEqual(['svg']);
	expect(screen.getByText('Rechnung 4711').closest('.opacity-60')).toBeNull();
}

describe('RelationsCard', () => {
	let fetchMock: ReturnType<typeof fakeApi>;

	/** The relations of the reminder as `relations` gives them; accepting answers `accepted`. */
	function serve(relations: Route = () => suggested, more: Routes = {}) {
		fetchMock = fakeApi({
			'GET /api/v1/documents/reminder/relations': relations,
			'GET /api/v1/documents/reminder/series': () => null,
			'POST /api/v1/documents/reminder/relations': () => accepted,
			...more
		});
		vi.stubGlobal('fetch', fetchMock);
	}

	beforeEach(() => serve());

	afterEach(() => {
		events.stop();
	});

	it('reads the relations anew when they changed elsewhere', async () => {
		const emit = streamEvents();
		let current = suggested;
		serve(() => current);
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		expect(await screen.findByText(m.relations_suggested())).toBeTruthy();
		current = accepted;
		// Another document's relations, and another field of this one: nothing to read.
		emit('document.updated', { document_id: 'other', fields: ['relations'] });
		emit('document.updated', { document_id: 'reminder', fields: ['title'] });
		await settled();
		expect(calls(fetchMock).filter((call) => call.endsWith('/relations'))).toHaveLength(1);
		emit('document.updated', { document_id: 'reminder', fields: ['relations'] });
		expect(await screen.findByText(m.relations_refers_to())).toBeTruthy();
		expect(screen.queryByText(m.relations_suggested())).toBeNull();
	});

	it('reads the relations once after a break of the stream, and anew at the next one', async () => {
		events.generation += 1;
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		expect(await screen.findByText(m.relations_suggested())).toBeTruthy();
		await settled(fetchMock);
		const reads = () => calls(fetchMock).filter((call) => call.endsWith('/relations')).length;
		expect(reads()).toBe(1);
		events.generation += 1;
		await waitFor(() => expect(reads()).toBe(2));
	});

	it('keeps the newest read when the answer of an older one comes late', async () => {
		const emit = streamEvents();
		const late = held();
		serve(
			inTurn(
				() => suggested,
				late.route,
				() => accepted
			)
		);
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		expect(await screen.findByText(m.relations_suggested())).toBeTruthy();
		emit('document.updated', { document_id: 'reminder', fields: ['relations'] });
		emit('document.updated', { document_id: 'reminder', fields: ['relations'] });
		expect(await screen.findByText(m.relations_refers_to())).toBeTruthy();
		late.answer(suggested);
		await settled();
		expect(screen.getByText(m.relations_refers_to())).toBeTruthy();
		expect(screen.queryByText(m.relations_suggested())).toBeNull();
	});

	it('keeps a read that started after a change when the answer of the change comes late', async () => {
		const user = userEvent.setup();
		const emit = streamEvents();
		const removed: Relations = { ...accepted, refers_to: [] };
		const accepting = held();
		serve(
			inTurn(
				() => suggested,
				() => removed
			),
			{ 'POST /api/v1/documents/reminder/relations': accepting.route }
		);
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		await user.click(
			await screen.findByRole('button', { name: m.relations_accept({ title: 'Rechnung 4711' }) })
		);
		await waitFor(() => expect(accepting.asked).toBe(1));
		emit('document.updated', { document_id: 'reminder', fields: ['relations'] });
		await waitFor(() => expect(screen.queryByText(m.relations_suggested())).toBeNull());
		accepting.answer(accepted);
		await settled();
		expect(screen.queryByText(m.relations_refers_to())).toBeNull();
	});

	it('marks a related document in the trash, and reads anew when one goes or comes back', async () => {
		const emit = streamEvents();
		const inTrash = {
			...accepted,
			refers_to: [
				{
					...accepted.refers_to[0],
					document: { ...accepted.refers_to[0].document, in_trash: true },
					changeable: false
				}
			]
		};
		let current = accepted;
		serve(() => current);
		const { container } = render(RelationsCard, {
			props: { documentId: 'reminder', lookup: null }
		});
		expect(await screen.findByText('Rechnung 4711')).toBeTruthy();
		expect(screen.queryByText(m.trash_related(), { exact: false })).toBeNull();
		expect(container.querySelector('.opacity-60')).toBeNull();
		current = inTrash;
		// A document the card does not show: nothing to read.
		emit('document.trashed', { document_id: 'other' });
		await settled();
		expect(calls(fetchMock).filter((call) => call.endsWith('/relations'))).toHaveLength(1);
		emit('document.trashed', { document_id: 'invoice' });
		expect(await screen.findByText(m.trash_related(), { exact: false })).toBeTruthy();
		expectIconDimmed(container);
		expect(
			screen.queryByRole('button', { name: m.relations_remove({ title: 'Rechnung 4711' }) })
		).toBeNull();
	});

	it('marks a related document that is hidden, and reads anew when one is hidden', async () => {
		const emit = streamEvents();
		const hidden = {
			...accepted,
			refers_to: [
				{ ...accepted.refers_to[0], document: { ...accepted.refers_to[0].document, hidden: true } }
			]
		};
		let current = accepted;
		serve(() => current);
		const { container } = render(RelationsCard, {
			props: { documentId: 'reminder', lookup: null }
		});
		expect(await screen.findByText('Rechnung 4711')).toBeTruthy();
		expect(screen.queryByText(m.hidden_related(), { exact: false })).toBeNull();
		expect(container.querySelector('.opacity-60')).toBeNull();
		current = hidden;
		emit('document.hidden', { document_id: 'invoice' });
		expect(await screen.findByText(m.hidden_related(), { exact: false })).toBeTruthy();
		expectIconDimmed(container);
	});

	it('says on the card that it could not load, and tries again', async () => {
		let down = true;
		serve(() => (down ? problem(500, { detail: 'boom' }) : suggested));
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		expect((await screen.findByRole('alert')).textContent).toContain('boom');
		down = false;
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(await screen.findByText('Rechnung 4711')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('shows a suggestion with its evidence and accepts it', async () => {
		const user = userEvent.setup();
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		expect(await screen.findByText('Rechnung 4711')).toBeTruthy();
		expect(screen.getByText(m.relations_suggested())).toBeTruthy();
		expect(
			screen.getByText(
				m.relations_evidence_fact({ kind: kindLabel('invoice_number'), value: '4711' })
			)
		).toBeTruthy();
		await user.click(
			screen.getByRole('button', { name: m.relations_accept({ title: 'Rechnung 4711' }) })
		);
		await waitFor(() => expect(screen.getByText(m.relations_refers_to())).toBeTruthy());
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/reminder/relations')).toEqual({
			document_id: 'invoice'
		});
		expect(screen.queryByText(m.relations_suggested())).toBeNull();
		// The row with the button pressed is gone: the focus goes on at what stands in its place.
		const row = screen.getByRole('button', { name: m.beam_open_named({ title: 'Rechnung 4711' }) });
		expect(document.activeElement).toBe(row);
		// The picker asks for nothing until it opens.
		expect(calls(fetchMock).join(' ')).not.toContain('limit=50');
	});

	it.each([
		['at the picker', {}, () => screen.getByRole('button', { name: m.relations_add() })],
		[
			'at the title where nothing can be added any more',
			{ editable: false },
			() => document.getElementById('relations-title')
		]
	])('goes on %s once a relation is removed, after asking', async (_, then, place) => {
		const user = userEvent.setup();
		serve(() => accepted, {
			'DELETE /api/v1/documents/reminder/relations/invoice': () => ({
				...accepted,
				refers_to: [],
				...then
			})
		});
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		await user.click(
			await screen.findByRole('button', { name: m.relations_remove({ title: 'Rechnung 4711' }) })
		);
		await user.click(await screen.findByRole('button', { name: m.relations_remove_short() }));
		expect(await screen.findByText(m.relations_none())).toBeTruthy();
		await waitFor(() => expect(document.activeElement).toBe(place()));
	});

	it('goes on at the picker, too, where the relation to remove is gone already', async () => {
		const user = userEvent.setup();
		let gone = false;
		serve(() => (gone ? { ...accepted, refers_to: [] } : accepted), {
			'DELETE /api/v1/documents/reminder/relations/invoice': () => problem(404)
		});
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		const button = await screen.findByRole('button', {
			name: m.relations_remove({ title: 'Rechnung 4711' })
		});
		gone = true; // in another tab
		await user.click(button);
		await user.click(await screen.findByRole('button', { name: m.relations_remove_short() }));
		expect(await screen.findByText(m.relations_none())).toBeTruthy();
		const add = screen.getByRole('button', { name: m.relations_add() });
		await waitFor(() => expect(document.activeElement).toBe(add));
	});

	it('goes on at the next suggestion once one is rejected, at the title after the last', async () => {
		const user = userEvent.setup();
		const [first] = suggested.suggested;
		const second = { ...first, document: other('offer', 'Angebot 12') };
		serve(() => ({ ...suggested, suggested: [first, second] }), {
			'DELETE /api/v1/documents/reminder/relations/invoice': () => ({
				...suggested,
				suggested: [second]
			}),
			'DELETE /api/v1/documents/reminder/relations/offer': () => ({ ...suggested, suggested: [] })
		});
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		const reject = (title: string) =>
			screen.findByRole('button', { name: m.relations_reject({ title }) });
		await user.click(await reject('Rechnung 4711'));
		await waitFor(async () => expect(document.activeElement).toBe(await reject('Angebot 12')));
		await user.keyboard('{Enter}');
		expect(await screen.findByText(m.relations_none())).toBeTruthy();
		expect(document.activeElement?.id).toBe('relations-title');
	});

	it.each([
		['remove', accepted, m.relations_remove({ title: 'Rechnung 4711' })],
		['reject', suggested, m.relations_reject({ title: 'Rechnung 4711' })],
		['accept', suggested, m.relations_accept({ title: 'Rechnung 4711' })]
	])(
		'goes back to the button to %s where the answer leaves the row',
		async (_, relations, press) => {
			const user = userEvent.setup();
			const change = held();
			serve(() => relations, {
				'POST /api/v1/documents/reminder/relations': change.route,
				'DELETE /api/v1/documents/reminder/relations/invoice': change.route
			});
			render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
			const button = await screen.findByRole('button', { name: press });
			await user.click(button);
			if (relations === accepted) {
				await user.click(await screen.findByRole('button', { name: m.relations_remove_short() }));
			}
			await waitFor(() => expect(isOff(button)).toBe(true));
			change.answer(problem(500));
			await waitFor(() => expect(isOff(button)).toBe(false));
			await waitFor(() => expect(document.activeElement).toBe(button));
			await settled();
			expect(document.activeElement).toBe(button);
		}
	);

	it('leaves the focus with someone who types elsewhere by the time of the answer', async () => {
		const user = userEvent.setup();
		const accepting = held();
		serve(() => suggested, {
			'POST /api/v1/documents/reminder/relations': accepting.route
		});
		const field = document.body.appendChild(document.createElement('input'));
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		await user.click(
			await screen.findByRole('button', { name: m.relations_accept({ title: 'Rechnung 4711' }) })
		);
		await user.click(field);
		await user.keyboard('Rech');
		accepting.answer(accepted);
		await screen.findByText(m.relations_refers_to());
		await settled();
		await user.keyboard('nung');
		expect(field.value).toBe('Rechnung');
		field.remove();
	});

	it('relates a document picked while another change runs, once that is done', async () => {
		const user = userEvent.setup();
		const first = held();
		const posted: unknown[] = [];
		serve(() => suggested, {
			'POST /api/v1/documents/reminder/relations': async (request) => {
				posted.push(await request.clone().json());
				return posted.length === 1 ? first.route() : accepted;
			},
			'GET /api/v1/documents': () => ({
				items: [listedOf({ id: 'later', title: 'Mahnung 2' })],
				next_cursor: null
			})
		});
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		await user.click(
			await screen.findByRole('button', { name: m.relations_accept({ title: 'Rechnung 4711' }) })
		);
		await waitFor(() => expect(posted).toHaveLength(1));
		await user.click(screen.getByRole('button', { name: m.relations_add() }));
		await user.click(await screen.findByText('Mahnung 2'));
		await turn();
		expect(posted).toHaveLength(1);
		first.answer(accepted);
		await waitFor(() =>
			expect(posted).toEqual([{ document_id: 'invoice' }, { document_id: 'later' }])
		);
	});

	it('says why a suggestion could not be accepted, and shows how it stands now', async () => {
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		serve(
			inTurn(
				() => suggested,
				() => ({ ...suggested, suggested: [] })
			),
			{
				'POST /api/v1/documents/reminder/relations': () => problem(409, { detail: 'It is gone.' })
			}
		);
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		await userEvent.click(
			await screen.findByRole('button', { name: m.relations_accept({ title: 'Rechnung 4711' }) })
		);
		expect(await screen.findByText(m.relations_none())).toBeTruthy();
		expect(failure).toHaveBeenCalledExactlyOnceWith('It is gone.');
	});

	it('offers no answer to a suggestion whose newer document one may not edit', async () => {
		const [first] = suggested.suggested;
		serve(() => ({
			...suggested,
			suggested: [first, { ...first, document: other('order', 'Auftrag 0815'), changeable: false }]
		}));
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		expect(await screen.findByText('Auftrag 0815')).toBeTruthy();
		const offered = (title: string) =>
			[m.relations_accept({ title }), m.relations_reject({ title })].map(
				(name) => screen.queryAllByRole('button', { name }).length
			);
		expect(offered('Rechnung 4711')).toEqual([1, 1]);
		expect(offered('Auftrag 0815')).toEqual([0, 0]);
	});

	it('offers nothing to change to a reader', async () => {
		const read = { ...accepted.refers_to[0], changeable: false };
		serve(() => ({ ...accepted, refers_to: [read], editable: false }));
		render(RelationsCard, { props: { documentId: 'reminder', lookup: null } });
		expect(await screen.findByText('Rechnung 4711')).toBeTruthy();
		// Only the help of the title and "Ansehen" (the title), nothing to change.
		expect(
			screen.getAllByRole('button').map((button) => button.getAttribute('aria-label'))
		).toEqual([
			m.hint_about({ name: m.relations_title() }),
			m.beam_open_named({ title: 'Rechnung 4711' })
		]);
	});

	it('opens both documents in the Beam, the newer first, the shared number marked', async () => {
		goTo('/ui/documents/reminder');
		const read = { ...accepted.refers_to[0], changeable: false };
		serve(() => ({ ...accepted, refers_to: [read], editable: false }), {
			'POST /api/v1/identifiers/refs': () => ({
				kind: 'invoice_number',
				value: '4711',
				ref: 'NDcxMQ'
			})
		});
		const user = userEvent.setup();
		render(RelationsCard, {
			props: { documentId: 'reminder', documentTitle: 'Mahnung', lookup: null }
		});
		await user.click(
			await screen.findByRole('button', { name: m.beam_open_named({ title: 'Rechnung 4711' }) })
		);
		await waitFor(() =>
			expect(testPage.state.beam).toEqual({
				ids: ['reminder', 'invoice'],
				index: 1,
				from: 'Mahnung',
				source: { kind: 'fact', identifier: 'invoice_number', ref: 'NDcxMQ' }
			})
		);
	});

	it('opens a newer document before this one, unmarked where the number has no reference', async () => {
		goTo('/ui/documents/reminder');
		const newer = { ...accepted.refers_to[0], document: other('answer', 'Antwort') };
		serve(() => ({ ...accepted, refers_to: [], referred_by: [newer] }), {
			'POST /api/v1/identifiers/refs': () => problem(500)
		});
		render(RelationsCard, {
			props: { documentId: 'reminder', documentTitle: 'Mahnung', lookup: null }
		});
		await userEvent.click(
			await screen.findByRole('button', { name: m.beam_open_named({ title: 'Antwort' }) })
		);
		await waitFor(() =>
			expect(testPage.state.beam).toEqual({
				ids: ['answer', 'reminder'],
				index: 0,
				from: 'Mahnung'
			})
		);
	});

	it('words the relation target in force since its date', async () => {
		goTo('/ui/documents/reminder');
		const slip = {
			...accepted.refers_to[0],
			document: other('contract', 'Arbeitsvertrag'),
			evidence: { kind: 'target', fact_kind: null, value: null, date: '2027-02-01' },
			changeable: false
		};
		serve(() => ({ ...accepted, refers_to: [slip], editable: false }));
		render(RelationsCard, {
			props: { documentId: 'reminder', documentTitle: 'Lohnabrechnung', lookup: null }
		});
		expect(
			await screen.findByText(m.relations_evidence_target_since({ date: formatDate('2027-02-01') }))
		).toBeTruthy();
	});

	it('words the number of one matter as its evidence and marks it in the Beam', async () => {
		goTo('/ui/documents/reminder');
		const letter = {
			...accepted.refers_to[0],
			document: other('first', 'Schadenmeldung'),
			evidence: { kind: 'fact', fact_kind: 'file_reference', value: 'SCH-2026-12345' },
			changeable: false
		};
		serve(() => ({ ...accepted, refers_to: [letter], editable: false }), {
			'POST /api/v1/identifiers/refs': () => ({
				kind: 'file_reference',
				value: 'SCH-2026-12345',
				ref: 'U0NI'
			})
		});
		const user = userEvent.setup();
		render(RelationsCard, {
			props: { documentId: 'reminder', documentTitle: 'Schreiben', lookup: null }
		});
		expect(
			await screen.findByText(
				m.relations_evidence_fact({ kind: kindLabel('file_reference'), value: 'SCH-2026-12345' })
			)
		).toBeTruthy();
		await user.click(
			screen.getByRole('button', { name: m.beam_open_named({ title: 'Schadenmeldung' }) })
		);
		await waitFor(() =>
			expect(testPage.state.beam).toEqual({
				ids: ['reminder', 'first'],
				index: 1,
				from: 'Schreiben',
				source: { kind: 'fact', identifier: 'file_reference', ref: 'U0NI' }
			})
		);
	});
});
