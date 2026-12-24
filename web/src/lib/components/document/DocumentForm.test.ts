import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { calls, fakeApi, json, noContent, type Routes } from '#lib/testing/api.ts';
import { documentOf as documentWith, processingOf } from '#lib/testing/documents.ts';
import { signIn } from '#lib/testing/session.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { settled } from '#lib/testing/time.ts';
import { events } from '#lib/events.svelte.ts';
import type { components } from '#lib/api/schema.ts';
import type { Mark, Review } from '#lib/document-view.ts';
import type { Item } from '#lib/masterdata-api.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { formatDate } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { formatMoment } from '#lib/i18n.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { choose, selectedValue } from '#lib/testing/select.ts';
import { toast } from 'svelte-sonner';
import { beforeNavigate, goto } from '$app/navigation';
import DocumentForm from './DocumentForm.svelte';
import { fieldOf, lookupOf, proposalOf, tagOf } from '#lib/testing/master-data.ts';
import type { Proposal } from '#lib/proposals.ts';
import { logEntry } from '#lib/testing/pipeline.ts';

type Document = components['schemas']['DocumentDetails'];

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const OWNER = '0199a6c4-0000-7000-8000-000000000001';
const SPACE = '0199a6c4-0000-7000-8000-0000000000d1';
const CONTACT = '0199a6c4-0000-7000-8000-0000000000c1';
const BANK = '0199a6c4-0000-7000-8000-0000000000c2';
const SIMILAR = '0199a6c4-0000-7000-8000-0000000000a1';
const INVOICE = '0199a6c4-0000-7000-8000-0000000000e1';
const NUMBER = '0199a6c4-0000-7000-8000-0000000000f1';
const NOTE = '0199a6c4-0000-7000-8000-0000000000f2';

const named = (id: string, name: string) => ({ id, name }) as Lookup['contacts'][number];

const lookup = lookupOf({
	contacts: [named(CONTACT, 'Stadtwerke Musterstadt'), named(BANK, 'Muster Bank')],
	documentTypes: [named(INVOICE, 'Rechnung')],
	tags: [],
	fields: [
		{
			id: NUMBER,
			name: 'Rechnungsnummer',
			data_type: 'text',
			document_type_ids: [INVOICE],
			required: false,
			required_document_type_ids: [INVOICE],
			choices: [],
			description: 'Die Nummer, unter der die Rechnung geführt wird'
		},
		{
			id: NOTE,
			name: 'Notiz',
			data_type: 'text',
			document_type_ids: null,
			required: false,
			required_document_type_ids: [],
			choices: []
		}
	],
	spaces: [
		{
			id: SPACE,
			name: 'Haushalt',
			personal_of: null,
			role: 'edit',
			members: [{ user_id: OWNER, role: 'edit', username: 'john', active: true }]
		}
	],
	users: []
});

function documentOf(
	status: Document['processing']['status'],
	lane: Document['lane'] = 'yellow'
): Document {
	return documentWith({
		lane,
		title: 'Stromrechnung März 2026',
		uploaded_by: OWNER,
		space_id: SPACE,
		document_type_id: INVOICE,
		document_date: '2026-03-12',
		fields: { [NUMBER]: 'R-2026-03-1182' },
		processing: processingOf({ status, nodes: [] })
	});
}

const place = { page: 1, boxes: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.02 }] };

function check(field: string, changes: Record<string, unknown> = {}) {
	return {
		field,
		outcome: 'ok',
		confidence: 1,
		reason: null,
		proposed: null,
		evidence: null,
		value: null,
		suggestion: null,
		new_name: null,
		quote_shows_value: null,
		locations: [],
		candidates: [],
		...changes
	};
}

const review = {
	document: {},
	open: [
		{
			node: 'judge',
			outcome: 'uncertain',
			reason: 'contact',
			fields: [
				check('contact', {
					outcome: 'uncertain',
					confidence: 0.62,
					reason: 'Name nur ähnlich',
					proposed: 'Stadtwerke Musterstadt GmbH',
					evidence: 'Stadtwerke Musterstadt GmbH',
					suggestion: CONTACT,
					quote_shows_value: true,
					locations: [place]
				})
			]
		}
	],
	nodes: [
		{
			node: 'judge',
			run: 1,
			outcome: 'uncertain',
			reason: 'contact',
			model_version: 'qwen3:8b',
			truncated: false,
			fields: [
				check('document_date', {
					evidence: 'Rechnungsdatum 12.03.2026',
					value: '2026-03-12',
					quote_shows_value: true,
					locations: [place]
				})
			]
		}
	]
} as unknown as Review;

let fetchMock: ReturnType<typeof fakeApi>;

/** No change, as a dry run says it: the dialog shows no rows. */
const NOTHING = { changed: [], rules: null, visibility: null, document: null };

/** The names proposed for doc-1, as `GET /proposals?document_id=doc-1` answers. */
let proposalsOfDocument: Proposal[] = [];

/** The API of the form for doc-1: confirming answers 202 with the document as it is then, a dry
 * run that nothing would change, saving with the document; `more` before these. The proposals
 * the form loads (`proposalsOfDocument`) are served beside `fetchMock`, which holds the form's
 * own requests, unless `more` routes them. */
function serve(more: Routes = {}) {
	fetchMock = fakeApi({
		'POST /api/v1/documents/doc-1/confirm': () => json(documentOf('completed', 'green'), 202),
		'POST /api/v1/documents/doc-1/dry-run': () => NOTHING,
		'PATCH /api/v1/documents/doc-1': () => documentOf('completed', 'green'),
		...more
	});
	const proposals = fakeApi({ 'GET /api/v1/proposals': () => proposalsOfDocument });
	const loads = (request: Request) =>
		request.method === 'GET' &&
		new URL(request.url).pathname === '/api/v1/proposals' &&
		!('GET /api/v1/proposals' in more);
	vi.stubGlobal('fetch', (request: Request) =>
		loads(request) ? proposals(request) : fetchMock(request)
	);
}

// A test starts once the popovers of the test before are gone, and types into a picker's search
// once its popover is the only one and has taken the focus.
const popovers = () => globalThis.document.querySelectorAll('[data-slot="popover-content"]');

async function typeInSearch(label: string, text: string) {
	await waitFor(() => {
		expect(popovers()).toHaveLength(1);
		expect(popovers()[0].contains(globalThis.document.activeElement)).toBe(true);
	});
	await userEvent.type(await screen.findByLabelText(label), text);
}

function props(overrides: Record<string, unknown> = {}) {
	return {
		document: documentOf('review'),
		lookup,
		review,
		editable: true,
		next: 'doc-2',
		onsaved: vi.fn(),
		onconfirmed: vi.fn(),
		onmarks: vi.fn<(marks: Mark[]) => void>(),
		onreveal: vi.fn(),
		...overrides
	};
}

beforeEach(async () => {
	await waitFor(() => expect(popovers()).toHaveLength(0));
	signIn('user', { id: OWNER });
	proposalsOfDocument = [];
	serve();
});

afterEach(() => {
	session.clear();
	masterDataDialogs.finishAll();
});

describe('DocumentForm', () => {
	it('groups the fields: basics, global ones and those of the type', () => {
		render(DocumentForm, props());
		// Below the page's h1 they are the next level, none skipped.
		const level = 2;
		expect(screen.getByRole('heading', { name: m.group_basics(), level })).toBeTruthy();
		expect(screen.getByRole('heading', { name: m.group_global(), level })).toBeTruthy();
		expect(
			screen.getByRole('heading', { name: m.group_type({ type: 'Rechnung' }), level })
		).toBeTruthy();
		const global = screen.getByRole('region', { name: m.group_global() });
		expect(within(global).getByLabelText('Notiz', { selector: 'input' })).toBeTruthy();
	});

	it('shows the fields in the order the API lists them (by position), not by name', () => {
		const amount = { ...lookup.fields[0], id: 'f-amount', name: 'Betrag', description: null };
		render(DocumentForm, props({ lookup: { ...lookup, fields: [...lookup.fields, amount] } }));
		const typed = screen.getByRole('region', { name: m.group_type({ type: 'Rechnung' }) });
		const labels = within(typed)
			.getAllByRole('textbox')
			.map((input) => input.id);
		expect(labels).toEqual([`field-${NUMBER}`, 'field-f-amount']);
	});

	it('locks a field Lekto computes, and shows from what when it is clicked', async () => {
		const DUE = '0199a6c4-0000-7000-8000-0000000000f9';
		const due = fieldOf({
			id: DUE,
			name: 'Zahlbar bis',
			key: 'zahlbar_bis',
			data_type: 'date',
			document_type_ids: [INVOICE],
			assignment: 'template',
			template: "{{ document_date | shift: '14 days' }}",
			description: 'Wann zu zahlen ist'
		});
		signIn('admin', { id: OWNER });
		serve({
			'POST /api/v1/templates/preview': () => ({
				used: ['document_date'],
				rendered: '2026-03-26',
				read: '2026-03-26',
				missing: null,
				error: null,
				values: { document_date: '12.03.2026' }
			}),
			'GET /api/v1/documents/doc-1/log': () => [
				logEntry('fields', 1, {
					model_version: 'fields:template',
					input: { cause: 'change', changed: ['document_date'] },
					output: { values: { [`field:${DUE}`]: '2026-03-26' } },
					started_at: '2026-12-12T09:14:00Z'
				})
			]
		});
		const document = {
			...documentOf('completed', 'green'),
			fields: { [NUMBER]: 'R-2026-03-1182', [DUE]: '2026-03-26' }
		};
		render(
			DocumentForm,
			props({ document, lookup: { ...lookup, fields: [...lookup.fields, due] } })
		);
		// No input to type in, no description for the model: the value, locked, marked.
		const locked = screen.getByRole('button', { name: /Zahlbar bis/ });
		expect(locked.textContent).toContain(formatDate('2026-03-26'));
		expect(screen.getByText(m.field_computed())).toBeTruthy();
		expect(screen.queryByText('Wann zu zahlen ist')).toBeNull();
		await userEvent.click(locked);
		await waitFor(() => expect(popovers()).toHaveLength(1));
		const info = popovers()[0] as HTMLElement;
		expect(await within(info).findByText('12.03.2026')).toBeTruthy();
		const when = m.computed_cause_change({ what: m.field_date() });
		expect(await within(info).findByText(when, { exact: false })).toBeTruthy();
		await userEvent.click(within(info).getByText(m.field_def_edit()));
		expect(masterDataDialogs.request).toMatchObject({ kind: 'fields', item: DUE });
	});

	it('never sends a field Lekto computes, also when it was computed anew while editing', async () => {
		const DUE = '0199a6c4-0000-7000-8000-0000000000f9';
		const due = fieldOf({
			id: DUE,
			name: 'Zahlbar bis',
			key: 'zahlbar_bis',
			data_type: 'date',
			document_type_ids: [INVOICE],
			assignment: 'template',
			template: "{{ document_date | shift: '14 days' }}"
		});
		const before = {
			...documentOf('completed', 'green'),
			fields: { [NUMBER]: 'R-2026-03-1182', [DUE]: '2026-03-26' }
		};
		const withDue = { ...lookup, fields: [...lookup.fields, due] };
		const { rerender } = render(
			DocumentForm,
			props({ document: before, lookup: withDue, review: null })
		);
		const note = globalThis.document.getElementById(`field-${NOTE}`) as HTMLInputElement;
		await userEvent.type(note, 'Bitte prüfen');
		// Another change computed it anew meanwhile: the form shows that, and sends only the note.
		const after = { ...before, fields: { ...before.fields, [DUE]: '2026-04-09' } };
		await rerender(props({ document: after, lookup: withDue, review: null }));
		const locked = screen.getByRole('button', { name: /Zahlbar bis/ });
		expect(locked.textContent).toContain(formatDate('2026-04-09'));
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		const sent = await fetchMock.mock.calls[0][0].json();
		expect(sent).toEqual({ fields: { [NOTE]: 'Bitte prüfen' } });
	});

	it('links from the contact to the facts of the document, when there are any', () => {
		const counts = { evidence: 2, unknown: 0, codes: 1 };
		render(DocumentForm, props({ factCounts: counts, factsHref: '/documents/d/content' }));
		const card = screen.getByRole('group', { name: m.field_contact() });
		// Counted in singular and plural; what there is none of is left out.
		const chip = within(card).getByRole('link', {
			name: `${m.facts_chip_evidence({ count: 2 })} · ${m.facts_chip_codes_one()}`
		});
		expect(chip.getAttribute('href')).toBe('/documents/d/content');
	});

	it('shows no link to the facts without them', () => {
		render(DocumentForm, props({ factCounts: { evidence: 0, unknown: 0, codes: 0 } }));
		expect(screen.queryByRole('link', { name: /Belege|evidence/ })).toBeNull();
	});

	it('shows each page of a quote once, and many behind +N', async () => {
		const pages = [1, 5, 7, 9, 9, 13, 14, 17, 18].map((page) => ({ ...place, page }));
		const many = structuredClone(review) as unknown as {
			open: { fields: { locations: unknown }[] }[];
		};
		many.open[0].fields[0].locations = pages;
		render(DocumentForm, props({ review: many as unknown as Review }));
		const card = screen.getByRole('group', { name: m.field_contact() });
		const chips = () => within(card).getAllByRole('button', { name: /Seite \d+$|page \d+$/ });
		// Eight pages (9 twice): six chips, two behind +2.
		expect(chips()).toHaveLength(6);
		await userEvent.click(within(card).getByRole('button', { name: m.source_more({ count: 2 }) }));
		expect(chips()).toHaveLength(8);
		expect(within(card).getByText('Stadtwerke Musterstadt GmbH', { selector: 'q' })).toBeTruthy();
	});

	it('tells under a field what belongs in it', () => {
		render(DocumentForm, props());
		const number = screen.getByRole('group', { name: /Rechnungsnummer/ });
		const hint = within(number).getByText('Die Nummer, unter der die Rechnung geführt wird');
		expect(number.getAttribute('aria-describedby')?.split(' ')).toContain(hint.id);
		const note = screen.getByRole('group', { name: 'Notiz' });
		expect(note.getAttribute('aria-describedby')).toBeNull();
	});

	it('shows an open field as a card with reason and quote', () => {
		render(DocumentForm, props());
		const card = screen.getByRole('group', { name: m.field_contact() });
		expect(within(card).getByText('Name nur ähnlich')).toBeTruthy();
		expect(within(card).getByText(m.review_evidence())).toBeTruthy();
		expect(within(card).getByText('Stadtwerke Musterstadt GmbH')).toBeTruthy();
		// The suggestion is preselected.
		const select = screen.getByRole('combobox', { name: m.field_contact() });
		expect(selectedValue(select)).toBe(CONTACT);
	});

	it('lists what the signals propose; a click takes one, a contradiction is marked', async () => {
		const proposals = {
			document: {},
			open: [
				{
					node: 'judge',
					outcome: 'uncertain',
					reason: 'contact',
					fields: [
						check('contact', {
							outcome: 'uncertain',
							confidence: 0.82,
							reason: 'the signals disagree',
							suggestion: CONTACT,
							candidates: [
								{
									value: CONTACT,
									label: 'Stadtwerke Musterstadt',
									contradicted: true,
									sources: [
										{ signal: 'signal_llm', names: false, score: 0.82, quote: 'Stadtwerk' },
										{ signal: 'signal_facts', names: false, named_in_text: true }
									]
								},
								{
									value: BANK,
									label: 'Muster Bank',
									contradicted: true,
									sources: [
										{
											signal: 'signal_neighbours',
											names: true,
											votes: 2,
											found: 3,
											documents: [SIMILAR]
										}
									]
								},
								{
									value: null,
									label: 'Muster Netz',
									contradicted: false,
									sources: [{ signal: 'signal_llm', names: false }]
								}
							]
						})
					]
				}
			],
			nodes: []
		} as unknown as Review;
		render(DocumentForm, props({ review: proposals }));
		const card = screen.getByRole('group', { name: m.field_contact() });
		expect(within(card).getByText(m.candidates_title())).toBeTruthy();
		// Only the value a signal names (the bank, by the similar documents) is marked.
		expect(within(card).getAllByText(m.candidate_contradicted())).toHaveLength(1);
		expect(within(card).getByText(m.candidate_named())).toBeTruthy();
		// The model's quote is read out, not only shown on hover.
		expect(within(card).getByText(`: ${m.rule_quoted({ text: 'Stadtwerk' })}`)).toBeTruthy();
		// A name that does not exist is proposed by who may not create it.
		expect(
			within(card).getByRole('button', { name: m.propose_named({ name: 'Muster Netz' }) })
		).toBeTruthy();
		expect(within(card).getByText(m.candidate_neighbours({ votes: 2, found: 3 }))).toBeTruthy();
		// A similar document shows in the Beam: a button, no link out of the document checked.
		expect(
			within(card).getByRole('button', { name: m.candidate_document({ number: 1 }) })
		).toBeTruthy();
		expect(
			within(card).queryByRole('link', { name: m.candidate_document({ number: 1 }) })
		).toBeNull();

		const select = screen.getByRole('combobox', { name: m.field_contact() });
		expect(selectedValue(select)).toBe(CONTACT);
		await userEvent.click(
			within(card).getByRole('button', { name: m.candidate_pick({ name: 'Muster Bank' }) })
		);
		expect(selectedValue(select)).toBe(BANK);
	});

	describe('a name the model read that does not exist yet', () => {
		const WATERWORKS = '0199a6c4-0000-7000-8000-0000000000d1';
		const TICKET = '0199a6c4-0000-7000-8000-0000000000d2';
		const proposed = (field: string, name: string) =>
			check(field, {
				outcome: 'uncertain',
				confidence: 0.4,
				reason: 'no value fits',
				reasons:
					field === 'contact'
						? [{ code: 'contact_new_proposed', params: { sender: name } }]
						: [{ code: 'type_new_proposed', params: { type: name } }],
				new_name: name,
				candidates: [
					{
						value: null,
						label: name,
						contradicted: false,
						sources: [{ signal: 'signal_llm', names: false }]
					}
				]
			});
		const unknown = {
			document: {},
			open: [
				{
					node: 'judge',
					outcome: 'uncertain',
					reason: 'contact',
					fields: [proposed('contact', 'Muster Netz'), proposed('document_type', 'Fahrkarte')]
				}
			],
			nodes: []
		} as unknown as Review;

		it('is an offer to an admin: its dialog with the name, what it makes is chosen', async () => {
			signIn('admin', { id: OWNER, username: 'admin' });
			render(DocumentForm, props({ review: unknown }));
			for (const [label, kind, name, id] of [
				[m.field_contact(), 'contacts', 'Muster Netz', WATERWORKS],
				[m.field_document_type(), 'document-types', 'Fahrkarte', TICKET]
			] as const) {
				const card = screen.getByRole('group', { name: label });
				// The offer says it is new; no line of its own tells so, nothing offers to propose it.
				expect(within(card).queryByText(m.candidate_new())).toBeNull();
				expect(within(card).queryByRole('button', { name: m.propose_named({ name }) })).toBeNull();
				await userEvent.click(within(card).getByRole('button', { name: m.create_named({ name }) }));
				expect(masterDataDialogs.nested).toMatchObject([{ kind, name, fromDocument: 'doc-1' }]);
				masterDataDialogs.finish({ id, name } as Item);
				const select = screen.getByRole('combobox', { name: label });
				await waitFor(() => expect(selectedValue(select)).toBe(id));
				// Shown by its name before the page's lookup holds it.
				expect(select.textContent).toContain(name);
				// The card takes it as what it is now: no offer to make it again, the reason says so.
				expect(within(card).queryByRole('button', { name: m.create_named({ name }) })).toBeNull();
				expect(within(card).getByRole('button', { name: m.candidate_pick({ name }) })).toBeTruthy();
				expect(
					within(card).getByText(
						kind === 'contacts' ? m.review_made_contact({ name }) : m.review_made_type({ name })
					)
				).toBeTruthy();
			}
		});

		it('takes a name made since like any other candidate, for everybody', async () => {
			const since = lookupOf({
				...lookup,
				contacts: [...lookup.contacts, named(WATERWORKS, 'Muster Netz')]
			});
			render(DocumentForm, props({ review: unknown, lookup: since }));
			const card = screen.getByRole('group', { name: m.field_contact() });
			expect(within(card).queryByText(m.candidate_new())).toBeNull();
			expect(
				within(card).queryByRole('button', { name: m.propose_named({ name: 'Muster Netz' }) })
			).toBeNull();
			expect(within(card).getByText(m.review_made_contact({ name: 'Muster Netz' }))).toBeTruthy();
			await userEvent.click(
				within(card).getByRole('button', { name: m.candidate_pick({ name: 'Muster Netz' }) })
			);
			await waitFor(() =>
				expect(selectedValue(screen.getByRole('combobox', { name: m.field_contact() }))).toBe(
					WATERWORKS
				)
			);
			// What the field holds now is marked among the candidates, with a word.
			expect(within(card).getByText(m.candidate_held()).closest('li')?.textContent).toContain(
				'Muster Netz'
			);
			// The type nobody made is still to be proposed.
			const type = screen.getByRole('group', { name: m.field_document_type() });
			expect(
				within(type).getByRole('button', { name: m.propose_named({ name: 'Fahrkarte' }) })
			).toBeTruthy();
		});

		it('chooses nothing when the dialog closes without making it', async () => {
			signIn('admin', { id: OWNER, username: 'admin' });
			render(DocumentForm, props({ review: unknown }));
			const select = screen.getByRole('combobox', { name: m.field_contact() });
			const before = selectedValue(select);
			await userEvent.click(
				screen.getByRole('button', { name: m.create_named({ name: 'Muster Netz' }) })
			);
			masterDataDialogs.finish(null);
			await waitFor(() => expect(masterDataDialogs.nested).toHaveLength(0));
			expect(selectedValue(select)).toBe(before);
		});

		it('is proposed by others, who may not make master data, and then waits', async () => {
			const made = proposalOf({
				name: 'Muster Netz',
				documents: [
					{
						document_id: 'doc-1',
						title: 'Rechnung',
						proposed_by: OWNER,
						proposed_at: '2026-12-18T09:00:00Z'
					}
				],
				proposed_by: [OWNER]
			});
			serve({ 'POST /api/v1/proposals': () => json(made, 201) });
			render(DocumentForm, props({ review: unknown }));
			const card = screen.getByRole('group', { name: m.field_contact() });
			expect(within(card).queryByText(m.candidate_new())).toBeNull();
			expect(
				within(card).queryByRole('button', { name: m.create_named({ name: 'Muster Netz' }) })
			).toBeNull();
			await userEvent.click(
				within(card).getByRole('button', { name: m.propose_named({ name: 'Muster Netz' }) })
			);
			// Its dialog with the name filled in, to be changed.
			const dialog = await screen.findByRole('dialog', { name: m.propose_title_contact() });
			expect(within(dialog).getByRole<HTMLInputElement>('textbox').value).toBe('Muster Netz');
			await userEvent.click(within(dialog).getByRole('button', { name: m.propose_submit() }));
			const sent = fetchMock.mock.calls.find(
				([request]) => new URL(request.url).pathname === '/api/v1/proposals'
			);
			expect(await sent?.[0].json()).toEqual({
				kind: 'contact',
				name: 'Muster Netz',
				document_id: 'doc-1'
			});
			// The candidate now says where it stands, and that confirming need not wait.
			expect(await within(card).findByText(m.proposal_state_open())).toBeTruthy();
			expect(
				within(card).getByText(
					m.proposal_waits_mine({
						date: formatDate('2026-12-18T09:00:00Z', { dateStyle: 'medium' })
					})
				)
			).toBeTruthy();
			expect(within(card).getByText(m.proposal_confirm_now_contact())).toBeTruthy();
			expect(
				within(card).queryByRole('button', { name: m.propose_named({ name: 'Muster Netz' }) })
			).toBeNull();
		});

		it('advises to wait with confirming while a proposed type waits', async () => {
			// Its fields are read once it is created, in a document not confirmed yet.
			proposalsOfDocument = [
				proposalOf({ id: 'p-type', kind: 'document_type', name: 'Fahrkarte', status: 'open' })
			];
			const type = { ...unknown, open: [{ ...unknown.open[0], reason: 'document_type' }] };
			const untyped = { ...documentOf('review'), document_type_id: null };
			render(DocumentForm, props({ review: type, document: untyped }));
			const card = screen.getByRole('group', { name: m.field_document_type() });
			expect(await within(card).findByText(m.proposal_wait_document_type())).toBeTruthy();
			expect(within(card).queryByText(m.proposal_confirm_now_contact())).toBeNull();
		});

		it('shows a done proposal no more at the name it was made from', async () => {
			// Created under another name: the candidate may be proposed again, it waits no more.
			const done = proposalOf({
				id: 'p-done',
				name: 'Muster Netz',
				status: 'done',
				decided_by: 'u-admin',
				decided_at: '2026-12-19T10:00:00Z',
				made_id: 'c-other'
			});
			const other = proposalOf({ id: 'p-other', name: 'Andere Firma', status: 'rejected' });
			proposalsOfDocument = [done, other];
			render(DocumentForm, props({ review: unknown }));
			const card = screen.getByRole('group', { name: m.field_contact() });
			// Loaded once the rejected one of another name shows.
			expect(await within(card).findByText(m.proposal_state_rejected())).toBeTruthy();
			expect(within(card).queryByText(m.proposal_state_open())).toBeNull();
			expect(
				within(card).getByRole('button', { name: m.propose_named({ name: 'Muster Netz' }) })
			).toBeTruthy();
		});

		it('shows a rejected proposal with its note, and one made from it as made', async () => {
			// Its name kept on one line, as the API keeps it, is the candidate's all the same.
			const rejected = proposalOf({
				id: 'p-rejected',
				name: 'Muster\tNetz',
				status: 'rejected',
				decided_by: 'u-admin',
				decided_at: '2026-12-19T10:00:00Z',
				note: 'Gibt es schon als „Netz Muster GmbH“.'
			});
			proposalsOfDocument = [rejected];
			render(DocumentForm, props({ review: unknown }));
			const card = screen.getByRole('group', { name: m.field_contact() });
			expect(await within(card).findByText(m.proposal_state_rejected())).toBeTruthy();
			expect(within(card).getByText('Gibt es schon als „Netz Muster GmbH“.')).toBeTruthy();
			// Rejected, it is not offered again here.
			expect(
				within(card).queryByRole('button', { name: m.propose_named({ name: 'Muster Netz' }) })
			).toBeNull();
		});

		const cards = () => ({
			contact: screen.getByRole('group', { name: m.field_contact() }),
			type: screen.getByRole('group', { name: m.field_document_type() })
		});

		it('is offered to propose to who may only edit, for the kind they may not create', async () => {
			for (const [roles, contact, type] of [
				[[], 'propose', 'propose'],
				[['manage:contacts_create'], 'create', 'propose'],
				[['manage:document_types_create'], 'propose', 'create'],
				// The right to maintain does not include creating here, nor a neighbour's.
				[['manage:contacts', 'manage:tags_create'], 'propose', 'propose']
			] as const) {
				signIn('user', { id: OWNER, roles: [...roles] });
				const view = render(DocumentForm, props({ review: unknown }));
				const offered = (card: HTMLElement, name: string) =>
					within(card).queryByRole('button', { name: m.create_named({ name }) })
						? 'create'
						: within(card).queryByRole('button', { name: m.propose_named({ name }) })
							? 'propose'
							: 'none';
				expect([
					offered(cards().contact, 'Muster Netz'),
					offered(cards().type, 'Fahrkarte')
				]).toEqual([contact, type]);
				view.unmount();
			}
		});

		it('is offered to propose to nobody who may not edit the document', async () => {
			for (const roles of [[], ['manage:contacts_create']] as const) {
				signIn('user', { id: OWNER, roles: [...roles] });
				const view = render(DocumentForm, props({ review: unknown, editable: false }));
				for (const [card, name] of [
					[cards().contact, 'Muster Netz'],
					[cards().type, 'Fahrkarte']
				] as const) {
					expect(
						within(card).queryByRole('button', { name: m.propose_named({ name }) })
					).toBeNull();
				}
				view.unmount();
			}
		});

		it('asks for the proposals of the document only for who edits it', async () => {
			const asked = () =>
				calls(fetchMock).filter((call) => call.startsWith('GET /api/v1/proposals'));
			serve({ 'GET /api/v1/proposals': () => [] });
			const reading = render(DocumentForm, props({ review: unknown, editable: false }));
			await settled();
			expect(asked()).toEqual([]);
			reading.unmount();
			serve({ 'GET /api/v1/proposals': () => [] });
			render(DocumentForm, props({ review: unknown }));
			await waitFor(() => expect(asked()).toEqual(['GET /api/v1/proposals?document_id=doc-1']));
		});
	});

	it('tells where a green value comes from, and marks required fields', async () => {
		const green = {
			document: {},
			open: [],
			nodes: [
				{
					node: 'judge',
					run: 1,
					outcome: 'ok',
					reason: null,
					model_version: 'qwen3:8b',
					truncated: false,
					fields: [
						check('document_type', {
							value: INVOICE,
							candidates: [
								{
									value: INVOICE,
									label: 'Rechnung',
									contradicted: false,
									sources: [
										{ signal: 'signal_llm', names: true },
										{ signal: 'signal_classifier', names: true, score: 0.94 }
									]
								}
							]
						})
					]
				}
			]
		} as unknown as Review;
		render(
			DocumentForm,
			props({ document: documentOf('completed', 'green'), review: green, next: null })
		);
		const kind = screen.getByRole('group', { name: m.field_document_type() });
		await userEvent.click(within(kind).getByRole('button', { name: m.sources_details() }));
		// The box lies in a layer over the page, outside the field.
		expect(await screen.findByText(m.candidate_classifier({ score: '94%' }))).toBeTruthy();
		expect(screen.getByText(m.candidate_llm())).toBeTruthy();

		const number = screen.getByRole('group', { name: /Rechnungsnummer/ });
		expect(within(number).getByText(`(${m.field_required()})`)).toBeTruthy();
		const note = screen.getByRole('group', { name: 'Notiz' });
		expect(within(note).queryByText(`(${m.field_required()})`)).toBeNull();
	});

	it('marks the quote of the field under the pointer, while the value is the checked one', async () => {
		const onmarks = vi.fn<(marks: Mark[]) => void>();
		const onquotes = vi.fn<(quotes: string[]) => void>();
		render(DocumentForm, props({ onmarks, onquotes }));
		const dated = screen.getByRole('group', { name: m.field_date() });
		await fireEvent.mouseEnter(dated);
		await tick();
		// On the pages, and in the text.
		expect(onmarks).toHaveBeenLastCalledWith([
			{ key: 'document_date', label: m.field_date(), ...place, derived: false, pinned: false }
		]);
		expect(onquotes).toHaveBeenLastCalledWith(['Rechnungsdatum 12.03.2026']);
		const input = screen.getByLabelText(m.field_date(), { selector: 'input' });
		await fireEvent.input(input, { target: { value: '2026-04-01' } });
		await tick();
		expect(onmarks).toHaveBeenLastCalledWith([]);
		expect(onquotes).toHaveBeenLastCalledWith([]);
	});

	it('jumps to a source from its page', async () => {
		const onreveal = vi.fn();
		render(DocumentForm, props({ onreveal }));
		const card = screen.getByRole('group', { name: m.field_contact() });
		await userEvent.click(within(card).getByRole('button', { name: m.source_jump({ page: 1 }) }));
		expect(onreveal).toHaveBeenCalledWith(place);
	});

	it('confirms every open field at once and goes on to the next document', async () => {
		const onconfirmed = vi.fn();
		render(DocumentForm, props({ onconfirmed }));
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		const request = fetchMock.mock.calls[0][0];
		expect(new URL(request.url).pathname).toBe('/api/v1/documents/doc-1/confirm');
		expect(await request.json()).toEqual({
			changes: { contact_id: CONTACT },
			accept_suggestions: false
		});
		expect(onconfirmed).toHaveBeenCalledWith('doc-2');
	});

	it('confirms a green document a rule put up for review as it is', async () => {
		const onconfirmed = vi.fn();
		const reviews = [
			{
				reason: { code: 'text' as const, params: { text: 'Kündigungsfrist endet' }, rule: 'Frist' },
				rule_id: 'r1',
				version: 3,
				since: '2027-03-17T06:00:00Z',
				by_resubmission: false
			}
		];
		const green = { ...documentOf('completed', 'green'), reviews };
		render(DocumentForm, props({ document: green, review: null, onconfirmed }));
		const box = screen.getByRole('status', { name: m.inbox_group_review() });
		expect(within(box).getByText('Kündigungsfrist endet')).toBeTruthy();
		expect(
			within(box).getByText(
				m.review_rule_meta({ rule: 'Frist', version: '3', since: formatMoment(reviews[0].since) })
			)
		).toBeTruthy();
		await userEvent.click(within(box).getByRole('button', { name: m.review_confirm() }));
		const request = fetchMock.mock.calls[0][0];
		expect(new URL(request.url).pathname).toBe('/api/v1/documents/doc-1/confirm');
		expect(await request.json()).toEqual({ accept_suggestions: false });
		expect(onconfirmed).toHaveBeenCalledWith('doc-2');
	});

	it('puts off a due resubmission beside the review of its rule, and moves on', async () => {
		const onconfirmed = vi.fn();
		const due = {
			day: serverDay.today(),
			note: 'Zahlung prüfen',
			set_at: '2027-03-10T09:00:00Z',
			set_by: OWNER,
			rule_id: null
		};
		serve({
			'GET /api/v1/rules/dates': () => ({ time: '06:00', time_zone: 'Europe/Berlin' }),
			'POST /api/v1/documents/doc-1/resubmission/later': () => noContent()
		});
		const reviews = [
			{
				reason: {
					code: 'text' as const,
					params: { text: 'Zahlung prüfen' },
					rule: 'Wiedervorlage'
				},
				rule_id: 'r1',
				version: 1,
				since: '2027-03-17T06:00:00Z',
				by_resubmission: true
			}
		];
		const green = { ...documentOf('completed', 'green'), reviews, resubmission: due };
		render(DocumentForm, props({ document: green, review: null, onconfirmed }));
		const box = screen.getByRole('status', { name: m.inbox_group_review() });
		await userEvent.click(within(box).getByRole('button', { name: m.resubmission_later() }));
		await userEvent.click(await screen.findByRole('button', { name: m.document_resubmit() }));
		await waitFor(() => expect(onconfirmed).toHaveBeenCalledWith('doc-2'));
		expect(calls(fetchMock)).toContain('POST /api/v1/documents/doc-1/resubmission/later');
		expect(calls(fetchMock)).not.toContain('POST /api/v1/documents/doc-1/confirm');
	});

	it('leaves the confirming of a yellow document under a rule review to its form', () => {
		const reviews = [
			{
				reason: { code: 'text' as const, params: { text: 'Kündigungsfrist endet' }, rule: 'Frist' },
				rule_id: 'r1',
				version: 3,
				since: '2027-03-17T06:00:00Z',
				by_resubmission: false
			}
		];
		render(DocumentForm, props({ document: { ...documentOf('review'), reviews } }));
		const box = screen.getByRole('status', { name: m.inbox_group_review() });
		expect(within(box).getByText('Kündigungsfrist endet')).toBeTruthy();
		expect(within(box).queryByRole('button', { name: m.review_confirm() })).toBeNull();
		expect(within(box).queryByText(m.review_rules_hint())).toBeNull();
	});

	it('does not confirm a green document under a rule review while the form holds changes', async () => {
		const reviews = [
			{
				reason: { code: 'text' as const, params: { text: 'Kündigungsfrist endet' }, rule: 'Frist' },
				rule_id: 'r1',
				version: 3,
				since: '2027-03-17T06:00:00Z',
				by_resubmission: false
			}
		];
		const green = { ...documentOf('completed', 'green'), reviews };
		render(DocumentForm, props({ document: green, review: null }));
		const box = screen.getByRole('status', { name: m.inbox_group_review() });
		const confirm = within(box).getByRole('button', { name: m.review_confirm() });
		expect((confirm as HTMLButtonElement).disabled).toBe(false);
		expect(within(box).getByText(m.review_rules_hint())).toBeTruthy();
		await userEvent.type(screen.getByLabelText('Notiz', { selector: 'input' }), 'bezahlt');
		expect((confirm as HTMLButtonElement).disabled).toBe(true);
		expect(within(box).getByText(m.review_rules_held())).toBeTruthy();
		expect(within(box).queryByText(m.review_rules_hint())).toBeNull();
	});

	it('outside the inbox, shows a change as a dry run first', async () => {
		render(
			DocumentForm,
			props({ document: documentOf('completed', 'green'), review: null, next: null })
		);
		const button = screen.getByRole('button', { name: m.edit_review() });
		expect((button as HTMLButtonElement).disabled).toBe(true);
		expect(screen.queryByRole('button', { name: m.review_confirm() })).toBeNull();
		await userEvent.type(screen.getByLabelText('Notiz', { selector: 'input' }), 'bezahlt');
		expect((button as HTMLButtonElement).disabled).toBe(false);
	});

	it('does not save while a period is written in a way it cannot read', async () => {
		const PERIOD = '0199a6c4-0000-7000-8000-0000000000f3';
		const withPeriod = lookupOf({
			...lookup,
			fields: [
				...lookup.fields,
				{
					id: PERIOD,
					name: 'Bezugszeitraum',
					data_type: 'period',
					document_type_ids: null,
					required: false,
					required_document_type_ids: [],
					choices: []
				}
			]
		});
		render(
			DocumentForm,
			props({
				document: documentOf('completed', 'green'),
				review: null,
				next: null,
				lookup: withPeriod
			})
		);
		const button = screen.getByRole('button', { name: m.edit_review() }) as HTMLButtonElement;
		await userEvent.type(screen.getByLabelText('Notiz', { selector: 'input' }), 'bezahlt');
		expect(button.disabled).toBe(false);
		const notation = screen.getByLabelText(m.field_period_notation());
		await fireEvent.input(notation, { target: { value: '2026-1' } });
		await fireEvent.blur(notation);
		expect(screen.getByText(m.field_period_unreadable())).toBeTruthy();
		expect(button.disabled).toBe(true);
		await fireEvent.submit(button.form as HTMLFormElement);
		expect(fetchMock).not.toHaveBeenCalled();

		await fireEvent.input(notation, { target: { value: '2026-11' } });
		await fireEvent.blur(notation);
		expect(button.disabled).toBe(false);
		await userEvent.click(button);
		expect(fetchMock.mock.calls[0][0].url).toMatch(/\/dry-run$/);
		const sent = await fetchMock.mock.calls[0][0].json();
		expect(sent.fields).toMatchObject({
			[PERIOD]: { start: '2026-11-01', end: '2026-11-30' }
		});
	});

	describe('the filing box', () => {
		const ERIKA = '0199a6c4-0000-7000-8000-000000000002';
		const MINE = '0199a6c4-0000-7000-8000-0000000000d3';
		const ERIKAS = '0199a6c4-0000-7000-8000-0000000000d2';
		const household = lookupOf({
			...lookup,
			spaces: [
				{
					id: MINE,
					name: 'Personal',
					personal_of: OWNER,
					role: 'edit',
					members: [{ user_id: OWNER, role: 'edit', username: 'john', active: true }]
				},
				{
					id: SPACE,
					name: 'Haushalt',
					personal_of: null,
					role: 'edit',
					members: [
						{ user_id: OWNER, role: 'edit', username: 'john', active: true },
						{ user_id: ERIKA, role: 'read', username: 'erika', active: true }
					]
				}
			],
			users: [
				{ id: OWNER, username: 'john', role: 'user', personal_space_id: MINE },
				{ id: ERIKA, username: 'erika', role: 'user', personal_space_id: ERIKAS }
			]
		});
		const waitingOn = (fields: Record<string, unknown>) =>
			({
				document: {},
				open: [
					{
						node: 'judge',
						outcome: 'uncertain',
						reason: 'space',
						fields: [check('space', { outcome: 'uncertain', confidence: 0.89, ...fields })]
					}
				],
				nodes: []
			}) as unknown as Review;
		const suggesting = waitingOn({
			reason: 'suggests another space, which shows it to more people',
			suggestion: SPACE,
			candidates: [
				{
					value: SPACE,
					label: 'a shared space',
					contradicted: false,
					sources: [{ signal: 'signal_llm', names: true, recipient: false }]
				}
			]
		});
		const handingOver = waitingOn({
			reason: 'suggests another space, which shows it to more people',
			suggestion: ERIKAS,
			candidates: [
				{
					value: ERIKAS,
					label: "another user's personal space",
					contradicted: true,
					sources: [{ signal: 'signal_llm', names: true, recipient: true }]
				},
				{
					value: MINE,
					label: "the uploader's personal space",
					contradicted: true,
					sources: [{ signal: 'signal_neighbours', names: true, votes: 5, found: 5 }]
				}
			]
		});
		const disagreeing = waitingOn({
			reason: 'the signals name different spaces',
			unseen_by: [ERIKA],
			candidates: [
				{
					value: SPACE,
					label: 'a shared space',
					contradicted: true,
					sources: [{ signal: 'signal_llm', names: true, recipient: false }]
				},
				{
					value: MINE,
					label: "the uploader's personal space",
					contradicted: true,
					sources: [
						{ signal: 'signal_neighbours', names: true, votes: 4, found: 5 },
						{ signal: 'signal_classifier', names: false, score: 0.61 }
					]
				}
			]
		});
		const mine = (lane: Document['lane'] = 'yellow') => ({
			...documentOf('review', lane),
			space_id: MINE
		});
		const ok = () => serve();
		const radio = (name: string) =>
			screen.getByRole('radio', { name: (text) => text.includes(name) });
		const confirmButton = () =>
			screen.getByRole('button', { name: m.review_confirm() }) as HTMLButtonElement;

		it('stands above the basics while it waits for a decision, below the fields when not', () => {
			const { unmount } = render(
				DocumentForm,
				props({ document: mine(), review: suggesting, lookup: household })
			);
			const open = screen.getByTestId('filing-open');
			const basics = screen.getByRole('region', { name: m.group_basics() });
			expect(open.compareDocumentPosition(basics) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
			expect(screen.queryByTestId('filing-calm')).toBeNull();
			unmount();
			render(DocumentForm, props({ document: mine('green'), review: null, lookup: household }));
			const calm = screen.getByTestId('filing-calm');
			const global = screen.getByRole('region', { name: m.group_global() });
			expect(global.compareDocumentPosition(calm) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
			expect(screen.queryByTestId('filing-open')).toBeNull();
		});

		it('chooses the suggestion, says who sees it there, and accepts it', async () => {
			ok();
			render(
				DocumentForm,
				props({ document: mine(), review: suggesting, lookup: household, next: null })
			);
			expect(screen.getByText(m.filing_lead_move({ space: 'Haushalt' }))).toBeTruthy();
			const option = radio(m.filing_move({ space: 'Haushalt' })) as HTMLInputElement;
			expect(option.checked).toBe(true);
			expect(screen.getByText(m.filing_new_readers({ names: 'erika' }))).toBeTruthy();
			expect(screen.getByTestId('filing-hint').textContent).toContain(
				m.filing_hint_move_readers({ space: 'Haushalt', names: 'erika' })
			);
			await userEvent.click(confirmButton());
			expect(await fetchMock.mock.calls[0][0].json()).toEqual({
				changes: {},
				accept_suggestions: true
			});
		});

		it('keeps the space when the person chooses to leave it where it lies', async () => {
			ok();
			render(
				DocumentForm,
				props({ document: mine(), review: suggesting, lookup: household, next: null })
			);
			await userEvent.click(radio(m.filing_stay({ space: m.space_personal() })));
			expect(screen.queryByTestId('filing-hint')).toBeNull();
			await userEvent.click(confirmButton());
			expect(await fetchMock.mock.calls[0][0].json()).toEqual({
				changes: {},
				accept_suggestions: false
			});
		});

		it('suggests the hand-over with what speaks for it, and warns above "Confirm"', async () => {
			serve({
				'POST /api/v1/documents/doc-1/confirm': () => json({ id: 'doc-1', access: null }, 202)
			});
			const success = vi.spyOn(toast, 'success');
			render(
				DocumentForm,
				props({ document: mine(), review: handingOver, lookup: household, next: null })
			);
			expect(screen.getByText(m.filing_lead_hand_over({ name: 'erika' }))).toBeTruthy();
			expect((radio(m.move_hand_over({ name: 'erika' })) as HTMLInputElement).checked).toBe(true);
			expect(screen.getByText(m.filing_chip_recipient({ name: 'erika' }))).toBeTruthy();
			expect(screen.getByText(m.candidate_neighbours({ votes: 5, found: 5 }))).toBeTruthy();
			expect(
				screen.getByText(
					`${m.filing_hand_over_gone()} ${m.filing_hand_over_new({ name: 'erika' })}`
				)
			).toBeTruthy();
			expect(screen.getByTestId('filing-hint').textContent).toContain(
				m.filing_hint_hand_over({ name: 'erika' })
			);
			await userEvent.click(confirmButton());
			expect(await fetchMock.mock.calls[0][0].json()).toMatchObject({ accept_suggestions: true });
			await waitFor(() =>
				expect(success).toHaveBeenCalledWith(m.move_handed_over({ name: 'erika' }))
			);
		});

		it('chooses nothing when the signals disagree, warns of whom it names, and waits for a choice', async () => {
			ok();
			render(
				DocumentForm,
				props({ document: mine(), review: disagreeing, lookup: household, next: null })
			);
			expect(screen.getByText(m.filing_status_disagree())).toBeTruthy();
			expect(screen.getByText(m.filing_lead_disagree())).toBeTruthy();
			expect(
				screen.getAllByRole('radio').every((input) => !(input as HTMLInputElement).checked)
			).toBe(true);
			expect(screen.getByText(m.candidate_neighbours({ votes: 4, found: 5 }))).toBeTruthy();
			expect(screen.getByTestId('filing-unseen').textContent).toContain(
				m.space_named_unseen({ names: 'erika' })
			);
			expect(screen.getByTestId('filing-hint').textContent).toContain(m.filing_choose_first());
			expect(confirmButton().disabled).toBe(true);
			await userEvent.click(radio(m.filing_move({ space: 'Haushalt' })));
			expect(confirmButton().disabled).toBe(false);
			await userEvent.click(confirmButton());
			expect(await fetchMock.mock.calls[0][0].json()).toEqual({
				changes: {},
				accept_suggestions: false,
				space_id: SPACE
			});
		});

		it('confirms a document whose rules could not file it, once the person chose', async () => {
			ok();
			const waiting = {
				document: {},
				open: [
					{
						node: 'file',
						outcome: 'uncertain',
						reason: 'space',
						fields: [check('space', { outcome: 'uncertain', reason: 'no write access' })]
					}
				],
				nodes: []
			} as unknown as Review;
			render(
				DocumentForm,
				props({ document: documentOf('completed'), review: waiting, next: null })
			);
			expect(confirmButton().disabled).toBe(true);
			await userEvent.click(radio(m.filing_stay({ space: 'Haushalt' })));
			await userEvent.click(confirmButton());
			expect(await fetchMock.mock.calls[0][0].json()).toEqual({
				changes: {},
				accept_suggestions: false
			});
		});

		it('chooses the suggestion of a second open check, as the line says it', () => {
			const [rules] = waitingOn({ reason: 'no write access' }).open;
			const both = {
				...suggesting,
				open: [{ ...rules, node: 'file' as const }, ...suggesting.open]
			};
			render(
				DocumentForm,
				props({ document: mine(), review: both, lookup: household, next: null })
			);
			expect(screen.getByText(m.filing_lead_move({ space: 'Haushalt' }))).toBeTruthy();
			const move = m.filing_move({ space: 'Haushalt' });
			expect((radio(move) as HTMLInputElement).checked).toBe(true);
			expect(confirmButton().disabled).toBe(false);
		});

		it('hands over through "Another space" and says whom it went to', async () => {
			serve({
				'POST /api/v1/documents/doc-1/confirm': () => json({ id: 'doc-1', access: null }, 202)
			});
			const success = vi.spyOn(toast, 'success');
			const onconfirmed = vi.fn();
			render(
				DocumentForm,
				props({ document: mine(), review: suggesting, lookup: household, next: null, onconfirmed })
			);
			await choose(
				userEvent.setup(),
				screen.getByRole('combobox', { name: m.filing_other() }),
				ERIKAS
			);
			expect((radio(m.filing_other()) as HTMLInputElement).checked).toBe(true);
			expect(screen.getByTestId('filing-hint').textContent).toContain(
				m.filing_hint_hand_over({ name: 'erika' })
			);
			await userEvent.click(confirmButton());
			await waitFor(() => expect(onconfirmed).toHaveBeenCalledWith(null));
			expect(await fetchMock.mock.calls[0][0].json()).toMatchObject({ space_id: ERIKAS });
			expect(success).toHaveBeenCalledWith(m.move_handed_over({ name: 'erika' }));
		});

		it('shows where a settled document lies, who sees it, and moves it on request', async () => {
			const onmove = vi.fn();
			const decided = {
				...documentOf('completed', 'green'),
				space_id: SPACE,
				space_confirmed_at: '2026-10-22T09:50:00Z'
			};
			render(DocumentForm, props({ document: decided, review: null, lookup: household, onmove }));
			const calm = screen.getByTestId('filing-calm');
			expect(within(calm).getByText('Haushalt')).toBeTruthy();
			expect(within(calm).getByText(m.filing_you_edit())).toBeTruthy();
			expect(within(calm).getByText(m.filing_member_read({ name: 'erika' }))).toBeTruthy();
			expect(within(calm).getByText(m.filing_uploader_you({ name: 'john' }))).toBeTruthy();
			expect(within(calm).queryByText(m.filing_decided_lekto())).toBeNull();
			await userEvent.click(within(calm).getByRole('button', { name: m.filing_move_action() }));
			expect(onmove).toHaveBeenCalled();
		});

		it('offers no move while there is nowhere to move the document', () => {
			// The caller edits the document's space only and nobody else has a personal space.
			const alone = lookupOf({
				...household,
				spaces: [household.spaces[1]],
				users: [household.users[0]]
			});
			const decided = { ...documentOf('completed', 'green'), space_id: SPACE } as Document;
			render(
				DocumentForm,
				props({ document: decided, review: null, lookup: alone, onmove: vi.fn() })
			);
			const calm = screen.getByTestId('filing-calm');
			const move = within(calm).getByRole('button', { name: m.filing_move_action() });
			expect((move as HTMLButtonElement).disabled).toBe(true);
		});

		it('names readers of a document that is not green yet as reading it once it is', () => {
			render(
				DocumentForm,
				props({
					document: { ...documentOf('processing', null), space_id: SPACE },
					review: null,
					lookup: household
				})
			);
			const calm = screen.getByTestId('filing-calm');
			expect(within(calm).getByText(m.filing_member_read_later({ name: 'erika' }))).toBeTruthy();
			expect(within(calm).getByText(m.filing_decided_lekto())).toBeTruthy();
		});

		it('warns on a green document that someone it names does not see it where it lies', () => {
			const settled = {
				document: {},
				open: [],
				nodes: [
					{
						node: 'judge',
						fields: [
							check('space', {
								outcome: 'ok',
								reason: 'names someone who would not see it there',
								unseen_by: [ERIKA]
							})
						]
					}
				]
			} as unknown as Review;
			render(DocumentForm, props({ document: mine('green'), review: settled, lookup: household }));
			expect(screen.getByTestId('filing-unseen').textContent).toContain(
				m.space_named_unseen({ names: 'erika' })
			);
		});
	});

	it('lets a failed document with nothing to decide be changed instead of confirmed', () => {
		const failed = {
			document: {},
			open: [{ node: 'ocr', outcome: 'failed', reason: 'the PDF is damaged', fields: [] }],
			nodes: []
		} as unknown as Review;
		render(DocumentForm, props({ document: documentOf('failed', 'red'), review: failed }));
		expect(screen.getByText('the PDF is damaged')).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.review_confirm() })).toBeNull();
		expect(screen.getByRole('button', { name: m.edit_review() })).toBeTruthy();
	});

	it('lets a person classify a red document Lekto recognised nothing in, with no retry', async () => {
		// Repeating the judge with the same signals fails again.
		const nothing = {
			document: {},
			open: [
				{
					node: 'judge',
					outcome: 'failed',
					reason: 'nothing recognised: no contact, document type or date',
					reasons: [{ code: 'nothing_recognised', params: {} }],
					fields: ['contact', 'document_type', 'document_date'].map((field) =>
						check(field, { outcome: 'uncertain', confidence: 0, reason: 'none' })
					)
				}
			],
			nodes: []
		} as unknown as Review;
		render(
			DocumentForm,
			props({ document: documentOf('failed', 'red'), review: nothing, next: null })
		);
		expect(screen.queryByRole('button', { name: m.retry_node() })).toBeNull();
		await choose(userEvent, screen.getByRole('combobox', { name: m.field_contact() }), CONTACT);
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		const request = fetchMock.mock.calls[0][0];
		expect(new URL(request.url).pathname).toBe('/api/v1/documents/doc-1/confirm');
		expect(await request.json()).toEqual({
			changes: { contact_id: CONTACT, document_type_id: INVOICE, document_date: '2026-03-12' },
			accept_suggestions: false
		});
	});

	it('offers to repeat a failed node that leaves nothing to decide', () => {
		const failed = {
			document: {},
			open: [{ node: 'ocr', outcome: 'failed', reason: 'the PDF is damaged', fields: [] }],
			nodes: []
		} as unknown as Review;
		render(DocumentForm, props({ document: documentOf('failed', 'red'), review: failed }));
		expect(screen.getByRole('button', { name: m.retry_node() })).toBeTruthy();
	});

	it('after a corrected type leaves the fields and where processing resumes to the API', async () => {
		const OTHER = '0199a6c4-0000-7000-8000-0000000000e2';
		const typed = {
			document: {},
			open: [
				{
					node: 'fields',
					outcome: 'uncertain',
					reason: 'note',
					fields: [
						check(`field:${NOTE}`, { outcome: 'uncertain', reason: 'x', suggestion: 'bezahlt' })
					]
				}
			],
			nodes: []
		} as unknown as Review;
		const withOther = {
			...lookup,
			documentTypes: [...lookup.documentTypes, named(OTHER, 'Vertrag')]
		};
		render(DocumentForm, props({ review: typed, lookup: withOther, next: null }));
		await choose(userEvent, screen.getByRole('combobox', { name: m.field_document_type() }), OTHER);
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		expect(await fetchMock.mock.calls[0][0].json()).toEqual({
			changes: { document_type_id: OTHER, fields: { [NOTE]: 'bezahlt' } },
			accept_suggestions: false
		});
	});

	it('keeps a value entered by hand when the type is corrected', async () => {
		const OTHER = '0199a6c4-0000-7000-8000-0000000000e2';
		const ASN = '0199a6c4-0000-7000-8000-0000000000f9';
		const asn = fieldOf({
			id: ASN,
			name: 'Ablagenummer',
			required: true,
			assignment: 'manual'
		});
		const typed = {
			document: {},
			open: [
				{
					node: 'apply_rules',
					outcome: 'uncertain',
					reason: 'set by hand',
					fields: [check(`field:${ASN}`, { outcome: 'uncertain', reason: 'set by hand' })]
				}
			],
			nodes: []
		} as unknown as Review;
		const withOther = lookupOf({
			...lookup,
			documentTypes: [...lookup.documentTypes, named(OTHER, 'Vertrag')],
			fields: [...lookup.fields, asn]
		});
		render(DocumentForm, props({ review: typed, lookup: withOther, next: null }));
		expect(screen.getByText(m.review_by_hand())).toBeTruthy();
		await userEvent.type(document.getElementById(`field-${ASN}`) as HTMLInputElement, 'A-17');
		await choose(userEvent, screen.getByRole('combobox', { name: m.field_document_type() }), OTHER);
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		const sent = await fetchMock.mock.calls[0][0].json();
		expect(sent.changes.fields).toEqual({ [ASN]: 'A-17' });
		expect(sent).not.toHaveProperty('resume_at');
	});
});

describe('the topic', () => {
	const WORK = '0199a6c4-0000-7000-8000-0000000000b1';
	const HEALTH = '0199a6c4-0000-7000-8000-0000000000b2';
	const topic = (id: string, name: string) => tagOf({ id, name, scope: 'topic' });
	const topics = lookupOf({
		...lookup,
		contacts: [
			{ ...named(CONTACT, 'Stadtwerke Musterstadt'), topic_ids: [WORK, HEALTH] },
			{ ...named(BANK, 'Muster Bank'), topic_ids: [WORK] }
		],
		tags: [topic(WORK, 'Arbeit'), topic(HEALTH, 'Krankenversicherung')]
	});
	const filed = {
		...documentOf('completed', 'green'),
		contact_id: CONTACT,
		topic_id: HEALTH
	} as Document;
	const select = (label: string) => screen.getByRole('combobox', { name: label });
	// The topic is the tag picker with one choice: the chosen topic's chip, whose name opens the
	// choice, or the "+" chip.
	const topicField = () => globalThis.document.getElementById('doc-topic');
	const topicOpener = () =>
		topicField()!.querySelector<HTMLButtonElement>('button[aria-haspopup]')!;
	const topicName = () => {
		const opener = topicOpener();
		return opener.getAttribute('aria-label') === m.picker_add_topic_label()
			? ''
			: opener.textContent?.trim();
	};
	// The field's card, around the picker (named alike).
	const topicCard = () => screen.getAllByRole('group', { name: m.field_topic() })[0];
	// The popover's radios, found as elements.
	const options = () => [
		...globalThis.document.querySelectorAll<HTMLInputElement>('input[type="radio"]')
	];
	const chooseTopic = async (name: string) => {
		await userEvent.click(topicOpener());
		await waitFor(() => expect(options().length).toBeGreaterThan(0));
		await userEvent.click(options().find((option) => option.getAttribute('aria-label') === name)!);
		await waitFor(() => expect(options()).toEqual([]));
	};
	const clearTopic = (name: string) =>
		userEvent.click(
			within(topicField()!).getByRole('button', { name: m.rule_remove_value({ name }) })
		);
	// A closed dialog gives the page its pointer back a moment later.
	const closed = () =>
		waitFor(() => {
			expect(screen.queryByRole('dialog')).toBeNull();
			expect(globalThis.document.body.style.pointerEvents).not.toBe('none');
		});
	const topicChoices = async () => {
		await userEvent.click(topicOpener());
		await waitFor(() => expect(options().length).toBeGreaterThan(0));
		const names = options().map((option) => option.getAttribute('aria-label'));
		await userEvent.keyboard('{Escape}');
		await waitFor(() => expect(options()).toEqual([]));
		return names;
	};

	it('offers the contact’s topics and leaves one the next contact does not have', async () => {
		render(DocumentForm, props({ document: filed, lookup: topics, review: null }));
		expect(topicName()).toBe('Krankenversicherung');
		expect(await topicChoices()).toEqual(['Arbeit', 'Krankenversicherung']);
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(topicName()).toBe('');
		await chooseTopic('Arbeit');
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		// Another topic chosen with another contact is sent with it.
		expect(await fetchMock.mock.calls[0][0].json()).toEqual({ contact_id: BANK, topic_id: WORK });
		await userEvent.click(await screen.findByRole('button', { name: m.cancel() }));
		await closed();
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(await topicChoices()).toEqual(['Arbeit']);
		await choose(userEvent, select(m.field_contact()), m.value_unset());
		expect(topicField()).toBeNull();
	});

	it('has the field only for a contact with topics, and keeps a topic the document has', async () => {
		const PLAIN = '0199a6c4-0000-7000-8000-0000000000c3';
		const plain = lookupOf({
			...topics,
			contacts: [...topics.contacts, named(PLAIN, 'Ohne Themen')]
		});
		const field = topicField;
		const unknown = { ...filed, contact_id: null, topic_id: null } as Document;
		const view = render(DocumentForm, props({ document: unknown, lookup: plain, review: null }));
		expect(field()).toBeNull();
		await choose(userEvent, select(m.field_contact()), PLAIN);
		expect(field()).toBeNull();
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(field()).not.toBeNull();
		view.unmount();
		// A topic its contact no longer has stays in view.
		const left = { ...filed, contact_id: PLAIN, topic_id: WORK } as Document;
		render(DocumentForm, props({ document: left, lookup: plain, review: null }));
		expect(topicName()).toBe('Arbeit');
	});

	it('offers an admin, too, only the topics of the chosen contact', async () => {
		signIn('admin', { id: OWNER, username: 'admin' });
		const bank = { ...filed, contact_id: BANK, topic_id: null } as Document;
		const view = render(DocumentForm, props({ document: bank, lookup: topics, review: null }));
		expect(await topicChoices()).toEqual(['Arbeit']);
		view.unmount();
		// The stored topic is not offered again once another contact without it is chosen.
		render(DocumentForm, props({ document: filed, lookup: topics, review: null }));
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(topicName()).toBe('');
		expect(await topicChoices()).toEqual(['Arbeit']);
	});

	it('shows a topic Lekto only suggests as a card; a click takes it', async () => {
		const suggested = {
			document: {},
			open: [],
			nodes: [
				{
					node: 'judge',
					run: 1,
					outcome: 'ok',
					reason: null,
					model_version: 'qwen3:8b',
					truncated: false,
					fields: [
						check('topic', {
							reason: 'only one signal names it',
							suggestion: WORK,
							candidates: [
								{
									value: WORK,
									label: 'Arbeit',
									contradicted: false,
									sources: [{ signal: 'signal_llm', names: true }]
								}
							]
						})
					]
				}
			]
		} as unknown as Review;
		const empty = { ...filed, topic_id: null } as Document;
		render(DocumentForm, props({ document: empty, lookup: topics, review: suggested }));
		const card = topicCard();
		expect(within(card).getByText('only one signal names it')).toBeTruthy();
		await userEvent.click(
			within(card).getByRole('button', { name: m.candidate_pick({ name: 'Arbeit' }) })
		);
		expect(topicName()).toBe('Arbeit');
		// Taken, it is no suggestion any more.
		expect(within(topicCard()).queryByText('only one signal names it')).toBeNull();
	});
	// The dry run of the form's change: what it sends; the dialog is closed again.
	const sentPatch = async () => {
		const calls = fetchMock.mock.calls.length;
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		const body = await fetchMock.mock.calls[calls][0].json();
		await userEvent.click(await screen.findByRole('button', { name: m.cancel() }));
		await closed();
		return body;
	};

	it('leaves a topic the next contact does not enable to the API to clear', async () => {
		render(DocumentForm, props({ document: filed, lookup: topics, review: null }));
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(topicName()).toBe('');
		// Cleared by the contact, not by the person: no decision on the topic is sent.
		expect(await sentPatch()).toEqual({ contact_id: BANK });
	});

	it('keeps a topic the next contact enables, unless the person clears it', async () => {
		const working = { ...filed, topic_id: WORK } as Document;
		render(DocumentForm, props({ document: working, lookup: topics, review: null }));
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(topicName()).toBe('Arbeit');
		expect(await sentPatch()).toEqual({ contact_id: BANK });
		await clearTopic('Arbeit');
		expect(await sentPatch()).toEqual({ contact_id: BANK, topic_id: null });
	});

	it('lets an admin create a topic named as searched in its dialog; saving enables it at the contact', async () => {
		signIn('admin', { id: OWNER, username: 'admin' });
		const DENTAL = '0199a6c4-0000-7000-8000-0000000000b9';
		const bank = { ...filed, contact_id: BANK, topic_id: null } as Document;
		serve({ 'PATCH /api/v1/documents/doc-1': () => ({ ...bank, topic_id: DENTAL }) });
		const onenabled = vi.fn();
		render(DocumentForm, props({ document: bank, lookup: topics, review: null, onenabled }));
		await userEvent.click(topicOpener());
		await typeInSearch(m.picker_search_create(), 'Zahnzusatz');
		await userEvent.click(await screen.findByText(m.create_named({ name: 'Zahnzusatz' })));
		// The topic dialog takes over (the layout hosts it), the name filled in.
		expect(masterDataDialogs.nested).toMatchObject([{ kind: 'topics', name: 'Zahnzusatz' }]);
		masterDataDialogs.finish(topic(DENTAL, 'Zahnzusatz') as unknown as Item);
		await waitFor(() => expect(topicName()).toBe('Zahnzusatz'));
		expect(screen.getByText(m.topic_enables_hint())).toBeTruthy();
		expect(await sentPatch()).toEqual({ topic_id: DENTAL });
		// Saved, the master data load again: the contact enables it now.
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		await userEvent.click(await screen.findByRole('button', { name: m.edit_save() }));
		await waitFor(() => expect(onenabled).toHaveBeenCalledOnce());
	});

	it('leaves the way the page says when the rules file the document out of reach', async () => {
		signIn('admin', { id: OWNER, username: 'admin' });
		const bank = { ...filed, contact_id: BANK, topic_id: null } as Document;
		// The answer of a save that took the document away: its id, and no access.
		serve({ 'PATCH /api/v1/documents/doc-1': () => ({ id: bank.id, access: null }) });
		const onleave = vi.fn();
		const onsaved = vi.fn();
		vi.mocked(goto).mockClear();
		render(DocumentForm, props({ document: bank, lookup: topics, review: null, onleave, onsaved }));
		await chooseTopic('Arbeit');
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		await userEvent.click(await screen.findByRole('button', { name: m.edit_save() }));
		await waitFor(() => expect(onleave).toHaveBeenCalledOnce());
		// Not to the list without its place.
		expect(goto).not.toHaveBeenCalled();
		expect(onsaved).not.toHaveBeenCalled();
	});

	it('lets an admin create a contact or type named as searched in its dialog, chosen after', async () => {
		signIn('admin', { id: OWNER, username: 'admin' });
		const BAKERY = '0199a6c4-0000-7000-8000-0000000000c9';
		const REMINDER = '0199a6c4-0000-7000-8000-0000000000e9';
		const bank = { ...filed, contact_id: BANK, topic_id: null } as Document;
		render(DocumentForm, props({ document: bank, lookup: topics, review: null }));
		for (const [label, kind, name, id] of [
			[m.field_contact(), 'contacts', 'Bäckerei Muster', BAKERY],
			[m.field_document_type(), 'document-types', 'Mahnung', REMINDER]
		] as const) {
			// The popover of the field before closes as the dialog takes over: it must be gone.
			await waitFor(() => expect(popovers()).toHaveLength(0));
			await userEvent.click(select(label));
			await typeInSearch(m.picker_search_create(), name);
			await userEvent.click(await screen.findByText(m.create_named({ name })));
			expect(masterDataDialogs.nested).toMatchObject([{ kind, name }]);
			masterDataDialogs.finish({ id, name } as Item);
			await waitFor(() => expect(selectedValue(select(label))).toBe(id));
			expect(select(label).textContent).toContain(name);
		}
		expect(fetchMock).not.toHaveBeenCalled();
		expect(await sentPatch()).toEqual({ contact_id: BAKERY, document_type_id: REMINDER });
	});

	it('offers others no topic to create', async () => {
		render(DocumentForm, props({ document: filed, lookup: topics, review: null }));
		await userEvent.click(topicOpener());
		await typeInSearch(m.assignment_search(), 'Zahnzusatz');
		expect(screen.queryByText(m.create_named({ name: 'Zahnzusatz' }))).toBeNull();
	});

	it('offers who may create tags but not maintain contacts no topic to create', async () => {
		signIn('user', { id: OWNER, roles: ['manage:tags_create'] });
		const bank = { ...filed, contact_id: BANK, topic_id: null } as Document;
		render(DocumentForm, props({ document: bank, lookup: topics, review: null }));
		await userEvent.click(topicOpener());
		await typeInSearch(m.assignment_search(), 'Zahnzusatz');
		expect(screen.queryByText(m.create_named({ name: 'Zahnzusatz' }))).toBeNull();
	});

	describe('a topic the contact does not enable, by the right to maintain contacts', () => {
		// The document holds HEALTH, which its contact BANK does not enable: confirming or saving
		// it enables it there, which only who maintains the contacts may do.
		const ROLES = [
			[['manage:contacts'], true],
			[['manage:contacts_create', 'manage:tags'], false],
			[[], false]
		] as const;
		const stranger = { ...filed, contact_id: BANK, topic_id: HEALTH } as Document;
		const asked = {
			document: {},
			open: [
				{
					node: 'apply_rules',
					outcome: 'uncertain',
					reason: 'topic',
					fields: [check('topic', { outcome: 'uncertain', confidence: 0, reason: 'unsure' })]
				}
			],
			nodes: []
		} as unknown as Review;

		it.each(ROLES)('says so to who holds %j: %s', async (roles, hinted) => {
			signIn('user', { id: OWNER, roles: [...roles] });
			render(DocumentForm, props({ document: stranger, lookup: topics, review: null }));
			expect(screen.queryByText(m.topic_enables_hint()) !== null).toBe(hinted);
		});

		it.each(ROLES)('lets who holds %j confirm it: %s', async (roles, enables) => {
			signIn('user', { id: OWNER, roles: [...roles] });
			const onenabled = vi.fn();
			const onconfirmed = vi.fn();
			render(
				DocumentForm,
				props({
					document: { ...stranger, lane: 'yellow' },
					lookup: topics,
					review: asked,
					onenabled,
					onconfirmed
				})
			);
			await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
			await waitFor(() => expect(onconfirmed).toHaveBeenCalled());
			expect(onenabled).toHaveBeenCalledTimes(enables ? 1 : 0);
		});

		it.each(ROLES)('lets who holds %j save it: %s', async (roles, enables) => {
			signIn('user', { id: OWNER, roles: [...roles] });
			const onenabled = vi.fn();
			const onsaved = vi.fn();
			const bank = { ...filed, contact_id: BANK, topic_id: null } as Document;
			const before = lookupOf({
				...topics,
				contacts: [{ ...named(BANK, 'Muster Bank'), topic_ids: [WORK] }]
			});
			const view = render(
				DocumentForm,
				props({ document: bank, lookup: before, review: null, onenabled, onsaved })
			);
			await chooseTopic('Arbeit');
			// The contact stops enabling it while the form is open.
			await view.rerender(
				props({
					document: bank,
					lookup: lookupOf({
						...topics,
						contacts: [{ ...named(BANK, 'Muster Bank'), topic_ids: [] }]
					}),
					review: null,
					onenabled,
					onsaved
				})
			);
			await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
			await userEvent.click(await screen.findByRole('button', { name: m.edit_save() }));
			await waitFor(() => expect(onsaved).toHaveBeenCalled());
			expect(onenabled).toHaveBeenCalledTimes(enables ? 1 : 0);
		});
	});

	describe('the field of a topic no list holds', () => {
		// The contact enables a topic the master data do not list (yet): nothing to choose.
		const GONE = '0199a6c4-0000-7000-8000-0000000000bf';
		const bare = lookupOf({
			...topics,
			contacts: [{ ...named(BANK, 'Muster Bank'), topic_ids: [GONE] }],
			tags: []
		});
		const bank = { ...filed, contact_id: BANK, topic_id: null } as Document;

		it.each([
			[['manage:contacts'], true],
			[['manage:contacts_create', 'manage:tags_create'], false],
			[[], false]
		] as const)('is open to who holds %j, who may create one there: %s', async (roles, opens) => {
			signIn('user', { id: OWNER, roles: [...roles] });
			render(DocumentForm, props({ document: bank, lookup: bare, review: null }));
			expect(screen.queryByRole('button', { name: m.picker_add_topic_label() }) !== null).toBe(
				opens
			);
		});
	});

	it('confirms a topic the rules left open, also as none', async () => {
		const conflict = {
			document: {},
			open: [
				{
					node: 'apply_rules',
					outcome: 'uncertain',
					reason: 'topic',
					fields: [
						check('topic', {
							outcome: 'uncertain',
							confidence: 0,
							reason: 'rules set different values',
							suggestion: WORK
						})
					]
				}
			],
			nodes: []
		} as unknown as Review;
		const waiting = { ...documentOf('review'), contact_id: CONTACT, topic_id: null } as Document;
		render(DocumentForm, props({ document: waiting, lookup: topics, review: conflict }));
		const card = topicCard();
		expect(within(card).getByText('rules set different values')).toBeTruthy();
		expect(within(card).queryByText(m.source_none())).toBeNull();
		expect(topicName()).toBe('Arbeit');
		await clearTopic('Arbeit');
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		expect(await fetchMock.mock.calls[0][0].json()).toEqual({
			changes: { topic_id: null },
			accept_suggestions: false
		});
	});
});

describe('leaving the form', () => {
	/** A move from `from` to `to`, as the guard of unsaved changes sees it; its `cancel`. */
	function leave(to: string, from = '/ui/documents/doc-1') {
		const cancel = vi.fn();
		const guard = vi.mocked(beforeNavigate).mock.lastCall![0];
		guard({
			type: 'link',
			from: { url: new URL(from, 'http://lekto') },
			to: { url: new URL(to, 'http://lekto') },
			cancel
		} as unknown as Parameters<typeof guard>[0]);
		return cancel;
	}

	it('asks nothing for the suggestions it starts with, only for what the person changed', async () => {
		render(DocumentForm, props());
		// The open contact starts with the model's suggestion: no change of the person's.
		expect(selectedValue(screen.getByRole('combobox', { name: m.field_contact() }))).toBe(CONTACT);
		expect(leave('/ui/inbox')).not.toHaveBeenCalled();
		await userEvent.type(globalThis.document.getElementById('doc-title')!, ' neu');
		expect(leave('/ui/inbox')).toHaveBeenCalledOnce();
		// Another pane of the same document hides the form and keeps it; another tab does not.
		expect(leave('/ui/documents/doc-1?left=text&right=form')).not.toHaveBeenCalled();
		expect(leave('/ui/documents/doc-1?tab=properties')).toHaveBeenCalledOnce();
	});
});

describe('proposals of the document', () => {
	afterEach(() => events.stop());
	const proposed = (field: string, name: string) =>
		check(field, {
			outcome: 'uncertain',
			confidence: 0.4,
			reason: 'no value fits',
			reasons: [{ code: 'contact_new_proposed', params: { sender: name } }],
			new_name: name,
			candidates: [
				{
					value: null,
					label: name,
					contradicted: false,
					sources: [{ signal: 'signal_llm', names: false }]
				}
			]
		});
	const unknown = {
		document: {},
		open: [
			{
				node: 'judge',
				outcome: 'uncertain',
				reason: 'contact',
				fields: [proposed('contact', 'Muster Netz')]
			}
		],
		nodes: []
	} as unknown as Review;

	it('keeps the answer of the newest load of the proposals when an older one comes late', async () => {
		const open = proposalOf({ id: 'p-late', name: 'Muster Netz', status: 'open' });
		const rejected = { ...open, status: 'rejected' as const, note: 'Nein.', decided_by: 'u-x' };
		const answers: ((value: Proposal[]) => void)[] = [];
		let first = true;
		serve({
			'GET /api/v1/proposals': () => {
				// The load when the form opens answers at once (open); the next two wait.
				if (first) {
					first = false;
					return [open];
				}
				return new Promise<Proposal[]>((resolve) => answers.push(resolve));
			}
		});
		const send = streamEvents();
		render(DocumentForm, props({ review: unknown }));
		const card = screen.getByRole('group', { name: m.field_contact() });
		expect(await within(card).findByText(m.proposal_state_open())).toBeTruthy();
		send('proposal.changed', { proposal_id: 'p-late', proposal_kind: 'contact' });
		send('proposal.changed', { proposal_id: 'p-late', proposal_kind: 'contact' });
		await waitFor(() => expect(answers).toHaveLength(2));
		// The second load (rejected) answers first, the first (still open) after it.
		answers[1]([rejected]);
		await within(card).findByText(m.proposal_state_rejected());
		answers[0]([open]);
		await settled();
		expect(within(card).queryByText(m.proposal_state_rejected())).toBeTruthy();
		expect(within(card).queryByText(m.proposal_state_open())).toBeNull();
	});
});
