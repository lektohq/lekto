import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { tick } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import {
	calls,
	fakeApi,
	type InputError,
	problem,
	type Routes,
	ruleDates,
	held,
	inTurn,
	sentTo
} from '#lib/testing/api.ts';
import {
	documentOf as documentWith,
	processingOf,
	resubmissionOf,
	ruleReviewOf,
	OWNER,
	reviewOf,
	openNode,
	openCheck,
	nodeReviewOf,
	checkOf,
	candidateOf,
	sourceOf,
	changedOf
} from '#lib/testing/documents.ts';
import { typePartially } from '#lib/testing/date.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { leave } from '#lib/testing/leaving.ts';
import { signIn } from '#lib/testing/session.ts';
import { streamEvents } from '#lib/testing/events.ts';
import { payableBy, PAYABLE_PREVIEW, PAYABLE_BY } from '#lib/testing/templates.ts';
import { elapse, fakeTime, settled } from '#lib/testing/time.ts';
import { events } from '#lib/events.svelte.ts';
import type { components } from '#lib/api/schema.ts';
import type { Mark } from '#lib/document-view.ts';
import type { Item } from '#lib/masterdata-api.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import type { Lookup } from '#lib/masterdata.svelte.ts';
import { formatDate, formatMoment, quoted } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { presetDay } from '#lib/resubmission.ts';
import { serverDay } from '#lib/server-day.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { phone } from '#lib/phone.svelte.ts';
import { pathLabel } from '#lib/tags.ts';
import { choose, selectedValue } from '#lib/testing/select.ts';
import { toast } from 'svelte-sonner';
import { goto } from '$app/navigation';
import DocumentForm from './DocumentForm.svelte';
import {
	fieldOf,
	lookupOf,
	proposalOf,
	tagAt,
	tagOf,
	HOME,
	memberOf,
	householdOf,
	ERIKAS,
	JOHNS,
	ERIKA
} from '#lib/testing/master-data.ts';
import type { Proposal } from '#lib/proposals.ts';
import { logEntry } from '#lib/testing/pipeline.ts';
import { left } from '#lib/testing/layers.ts';

type Document = components['schemas']['DocumentDetails'];

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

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
	spaces: [{ id: HOME, name: 'Haushalt', members: [memberOf(OWNER, { username: 'john' })] }],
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
		space_id: HOME,
		document_type_id: INVOICE,
		document_date: '2026-03-12',
		fields: { [NUMBER]: 'R-2026-03-1182' },
		processing: processingOf({ status, nodes: [] })
	});
}

const place = { page: 1, boxes: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.02 }] };

const review = reviewOf({
	open: [
		openNode('judge', 'contact', [
			openCheck('contact', 'Name nur ähnlich', {
				confidence: 0.62,
				proposed: 'Stadtwerke Musterstadt GmbH',
				evidence: 'Stadtwerke Musterstadt GmbH',
				suggestion: CONTACT,
				quote_shows_value: true,
				locations: [place]
			})
		])
	],
	nodes: [
		nodeReviewOf(
			'judge',
			[
				checkOf('document_date', {
					evidence: 'Rechnungsdatum 12.03.2026',
					value: '2026-03-12',
					quote_shows_value: true,
					locations: [place]
				})
			],
			{ outcome: 'uncertain', reason: 'contact' }
		)
	]
});

/** The text recognition failed: nothing to decide. */
const UNREADABLE = reviewOf({
	open: [openNode('ocr', 'the PDF is damaged', [], { outcome: 'failed' })]
});

/** The open check of `field` for which the model read `name`, a contact or type that does not
 * exist yet. */
const proposed = (field: 'contact' | 'document_type', name: string) =>
	openCheck(field, 'no value fits', {
		reasons: [
			field === 'contact'
				? { code: 'contact_new_proposed', params: { sender: name } }
				: { code: 'type_new_proposed', params: { type: name } }
		],
		new_name: name,
		candidates: [candidateOf(null, name, [sourceOf('signal_llm', { names: false })])]
	});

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
		'POST /api/v1/documents/doc-1/confirm': () => documentOf('completed', 'green'),
		'POST /api/v1/documents/doc-1/dry-run': () => NOTHING,
		'PATCH /api/v1/documents/doc-1': () => changedOf(documentOf('completed', 'green')),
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
	masterDataDialogs.closeAll();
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
		const due = payableBy({ document_type_ids: [INVOICE], description: 'Wann zu zahlen ist' });
		signIn('admin', { id: OWNER });
		serve({
			'POST /api/v1/templates/preview': () => PAYABLE_PREVIEW,
			'GET /api/v1/documents/doc-1/log': () => [
				logEntry('fields', 1, {
					model_version: 'fields:template',
					input: { cause: 'change', changed: ['document_date'] },
					output: { values: { [`field:${PAYABLE_BY}`]: '2026-03-26' } },
					started_at: '2026-12-12T09:14:00Z'
				})
			]
		});
		const document = {
			...documentOf('completed', 'green'),
			fields: { [NUMBER]: 'R-2026-03-1182', [PAYABLE_BY]: '2026-03-26' }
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
		expect(masterDataDialogs.request).toMatchObject({ kind: 'fields', item: PAYABLE_BY });
	});

	it('never sends a field Lekto computes, also when it was computed anew while editing', async () => {
		const due = payableBy({ document_type_ids: [INVOICE], description: 'Wann zu zahlen ist' });
		const before = {
			...documentOf('completed', 'green'),
			fields: { [NUMBER]: 'R-2026-03-1182', [PAYABLE_BY]: '2026-03-26' }
		};
		const withDue = { ...lookup, fields: [...lookup.fields, due] };
		const { rerender } = render(
			DocumentForm,
			props({ document: before, lookup: withDue, review: null })
		);
		const note = globalThis.document.getElementById(`field-${NOTE}`) as HTMLInputElement;
		await userEvent.type(note, 'Bitte prüfen');
		// Another change computed it anew meanwhile: the form shows that, and sends only the note.
		const after = { ...before, fields: { ...before.fields, [PAYABLE_BY]: '2026-04-09' } };
		await rerender(props({ document: after, lookup: withDue, review: null }));
		const locked = screen.getByRole('button', { name: /Zahlbar bis/ });
		expect(locked.textContent).toContain(formatDate('2026-04-09'));
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		const sent = await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/dry-run');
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
		const none = { evidence: 0, unknown: 0, codes: 0 };
		render(DocumentForm, props({ factCounts: none, factsHref: '/documents/d/content' }));
		// Nor one that says nothing.
		expect(document.querySelector('a[href="/documents/d/content"]')).toBeNull();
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
		expect(within(card).getByText('Stadtwerke Musterstadt GmbH', { selector: 'q' })).toBeTruthy();
		// The suggestion is preselected.
		const select = screen.getByRole('combobox', { name: m.field_contact() });
		expect(selectedValue(select)).toBe(CONTACT);
	});

	it('lists what the signals propose; a click takes one, a contradiction is marked', async () => {
		const proposals = reviewOf({
			open: [
				openNode('judge', 'contact', [
					openCheck('contact', 'the signals disagree', {
						confidence: 0.82,
						suggestion: CONTACT,
						candidates: [
							candidateOf(
								CONTACT,
								'Stadtwerke Musterstadt',
								[
									sourceOf('signal_llm', { names: false, score: 0.82, quote: 'Stadtwerk' }),
									sourceOf('signal_facts', { names: false, named_in_text: true })
								],
								{ contradicted: true }
							),
							candidateOf(
								BANK,
								'Muster Bank',
								[sourceOf('signal_neighbours', { votes: 2, found: 3, documents: [SIMILAR] })],
								{ contradicted: true }
							),
							candidateOf(null, 'Muster Netz', [sourceOf('signal_llm', { names: false })])
						]
					})
				])
			]
		});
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
		const unknown = reviewOf({
			open: [
				openNode('judge', 'contact', [
					proposed('contact', 'Muster Netz'),
					proposed('document_type', 'Fahrkarte')
				])
			]
		});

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
			serve({ 'POST /api/v1/proposals': () => made });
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
			expect(await sentTo(fetchMock, 'POST /api/v1/proposals')).toEqual({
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
			expect(await within(card).findByText(m.proposal_confirm_now_document_type())).toBeTruthy();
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
			const { unmount } = render(DocumentForm, props({ review: unknown }));
			const card = () => within(screen.getByRole('group', { name: m.field_contact() }));
			expect(await card().findByText(m.proposal_state_rejected())).toBeTruthy();
			expect(card().getByText('Gibt es schon als „Netz Muster GmbH“.')).toBeTruthy();
			// Rejected, it is not offered again here.
			expect(
				card().queryByRole('button', { name: m.propose_named({ name: 'Muster Netz' }) })
			).toBeNull();
			unmount();

			const made = proposalOf({
				...rejected,
				status: 'done',
				note: '',
				made_id: WATERWORKS,
				documents: [
					{
						document_id: 'doc-1',
						title: 'Stromrechnung',
						proposed_by: OWNER,
						proposed_at: '2026-12-18T09:00:00Z'
					}
				]
			});
			proposalsOfDocument = [made];
			const since = lookupOf({
				...lookup,
				contacts: [...lookup.contacts, named(WATERWORKS, 'Muster Netz')],
				users: [{ id: 'u-admin', username: 'admin' }]
			});
			render(DocumentForm, props({ review: unknown, lookup: since }));
			const said = await card().findByText(m.proposal_made_mine({ name: 'admin' }));
			expect(said.closest('li')?.textContent).toContain('Muster Netz');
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
				// The right to maintain includes creating, not a neighbour's.
				[['manage:contacts', 'manage:tags'], 'create', 'propose']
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

	describe('who may only read', () => {
		it('finds every field off: what the API would refuse is not offered', () => {
			const TOPIC = '0199a6c4-0000-7000-8000-0000000000b1';
			const kinds = ['text', 'number', 'boolean', 'date', 'period', 'amount', 'choice'] as const;
			const full = lookupOf({
				...lookup,
				contacts: [{ ...named(CONTACT, 'Stadtwerke Musterstadt'), topic_ids: [TOPIC] }],
				tags: [
					tagOf({ id: TOPIC, name: 'Wohnung', scope: 'topic' }),
					tagOf({ id: 'tax', name: 'Steuer', scope: 'document' })
				],
				fields: kinds.map((kind) =>
					fieldOf({ id: kind, name: kind, data_type: kind, choices: ['eins', 'zwei'] })
				)
			});
			const filed = { contact_id: CONTACT, topic_id: TOPIC, tag_ids: ['tax'] };
			const document = { ...documentOf('review'), ...filed };
			/** What takes something now, each by the field it stands in, or by its name. */
			const open = (editable: boolean) => {
				const { container, unmount } = render(
					DocumentForm,
					props({ document, lookup: full, editable })
				);
				const controls = [...container.querySelectorAll('input, button')]
					.filter((control) => !isOff(control))
					.map(
						(control) => control.closest('[id^="doc-"], [id^="field-"]')?.id ?? control.ariaLabel
					);
				unmount();
				return new Set(controls);
			};
			// Every one of them takes something for who edits the document.
			const basics = ['title', 'date', 'contact', 'topic', 'type', 'tags'];
			const all = [...basics.map((part) => `doc-${part}`), ...kinds.map((kind) => `field-${kind}`)];
			expect([...open(true)]).toEqual(expect.arrayContaining(all));
			// A reader only goes to the place on the page a value was read from.
			expect([...open(false)]).toEqual([m.source_jump({ page: 1 })]);
		});

		it('confirms no review of a rule', () => {
			const reviews = [ruleReviewOf()];
			const green = { ...documentOf('completed', 'green'), reviews, confirmable: true };
			render(DocumentForm, props({ document: green, review: null, editable: false }));
			const box = screen.getByRole('status', { name: m.inbox_group_review() });
			expect(within(box).getByText('Kündigungsfrist endet')).toBeTruthy();
			expect(within(box).queryByRole('button', { name: m.review_confirm() })).toBeNull();
			expect(screen.getByText(m.edit_read_only())).toBeTruthy();
		});
	});

	it('tells where a green value comes from, and marks required fields', async () => {
		const green = reviewOf({
			nodes: [
				nodeReviewOf('judge', [
					checkOf('document_type', {
						value: INVOICE,
						candidates: [
							candidateOf(INVOICE, 'Rechnung', [
								sourceOf('signal_llm'),
								sourceOf('signal_classifier', { score: 0.94 })
							])
						]
					})
				])
			]
		});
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

	it('marks a field of a type as required only where the type asks for it, others by their own switch', async () => {
		const CONTRACT = '0199a6c4-0000-7000-8000-0000000000e2';
		const [number, note] = lookup.fields;
		const both = lookupOf({
			...lookup,
			documentTypes: [...lookup.documentTypes, named(CONTRACT, 'Vertrag')],
			fields: [
				{ ...number, document_type_ids: [INVOICE, CONTRACT] },
				{ ...note, required: true }
			]
		});
		const document = documentOf('completed', 'green');
		render(DocumentForm, props({ document, review: null, lookup: both }));
		const required = () =>
			['Rechnungsnummer', 'Notiz'].map((name) => {
				const field = screen.getByRole('group', { name: (text) => text.startsWith(name) });
				return within(field).queryByText(`(${m.field_required()})`) !== null;
			});
		expect(required()).toEqual([true, true]);
		const type = screen.getByRole('combobox', { name: m.field_document_type() });
		await choose(userEvent, type, CONTRACT);
		expect(required()).toEqual([false, true]);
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

	it.each([
		['for a moment', false],
		['until the next jump on a phone, where the pages take the place of the form', true]
	])('keeps the place jumped to marked %s', async (_name, narrow) => {
		phone.override(narrow);
		onTestFinished(() => phone.override(null));
		const onmarks = vi.fn<(marks: Mark[]) => void>();
		render(DocumentForm, props({ onmarks }));
		const dated = screen.getByRole('group', { name: m.field_date() });
		const jump = within(dated).getByRole('button', { name: m.source_jump({ page: 1 }) });
		const pinned = expect.objectContaining({ key: 'document_date', pinned: true });
		fakeTime();
		await fireEvent.click(jump);
		await elapse(2000);
		expect(onmarks).toHaveBeenLastCalledWith([pinned]);
		await elapse(500);
		expect(onmarks).toHaveBeenLastCalledWith(narrow ? [pinned] : []);
	});

	it('confirms every open field at once and goes on to the next document', async () => {
		const onconfirmed = vi.fn();
		render(DocumentForm, props({ onconfirmed }));
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
			changes: { contact_id: CONTACT },
			accept_suggestions: false
		});
		expect(onconfirmed).toHaveBeenCalledWith('doc-2');
	});

	it('opens no next document once the person switched that off, whichever way they decide', async () => {
		const onconfirmed = vi.fn();
		const due = resubmissionOf({ day: serverDay.today() });
		serve({
			...ruleDates(),
			'POST /api/v1/documents/doc-1/resubmission/later': () => ({ resubmission: due, rules: [] })
		});
		const view = render(DocumentForm, props({ onconfirmed }));
		await userEvent.click(screen.getByRole('checkbox', { name: m.review_next_document() }));
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		await waitFor(() => expect(onconfirmed.mock.calls).toEqual([[null]]));

		// It holds for the documents after it: one a rule put up for review, and one put off.
		const green = { ...documentOf('completed', 'green'), confirmable: true, resubmission: due };
		const reviews = [
			ruleReviewOf({ text: due.note, rule: 'Wiedervorlage', by_resubmission: true })
		];
		await view.rerender({ document: { ...green, reviews }, review: null });
		const box = screen.getByRole('status', { name: m.inbox_group_review() });
		await userEvent.click(within(box).getByRole('button', { name: m.review_confirm() }));
		await waitFor(() => expect(onconfirmed.mock.calls).toEqual([[null], [null]]));
		await userEvent.click(within(box).getByRole('button', { name: m.resubmission_later() }));
		await userEvent.click(await screen.findByRole('button', { name: m.document_resubmit() }));
		await waitFor(() => expect(onconfirmed.mock.calls).toEqual([[null], [null], [null]]));
	});

	it('confirms an emptied date as none, and leaves out what Lekto computes', async () => {
		const due = payableBy({ document_type_ids: [INVOICE] });
		const open = reviewOf({
			open: [
				openNode('judge', 'unsure', [
					openCheck('document_date', 'two dates', { suggestion: '2026-03-12' }),
					openCheck(`field:${PAYABLE_BY}`, 'needs a value')
				])
			]
		});
		const document = { ...documentOf('review'), document_date: null };
		const fields = [...lookup.fields, due];
		render(DocumentForm, props({ document, review: open, lookup: { ...lookup, fields } }));
		const date = globalThis.document.getElementById('doc-date') as HTMLInputElement;
		expect(date.value).toBe('2026-03-12');
		await fireEvent.input(date, { target: { value: '' } });
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
			changes: { document_date: null },
			accept_suggestions: false
		});
	});

	it('says what a step left open without a field, and what a rule asks of the title', () => {
		const open = reviewOf({
			open: [
				openNode('fields', 'no language model'),
				openNode('apply_rules', 'rules disagree', [
					openCheck('title', 'two rules set it', {
						reasons: [{ code: 'new_version_differs', params: {} }],
						suggestion: 'Strom'
					}),
					openCheck('review', 'a rule asks for a look')
				])
			]
		});
		const { container } = render(DocumentForm, props({ review: open }));
		const text = container.textContent?.replace(/\s+/g, ' ');
		const anew = `${m.review_read_anew()}: ${quoted('Strom')}`;
		for (const note of [
			`${m.node_fields()}: no language model`,
			`${m.field_title()}: ${m.reason_new_version_differs()} ${anew}`,
			`${m.field_review()}: a rule asks for a look`
		]) {
			expect(text).toContain(note);
		}
	});

	it('keeps the value of a field the type does not have in sight, in a group of its own', () => {
		const METER = '0199a6c4-0000-7000-8000-0000000000f5';
		const meter = fieldOf({ id: METER, name: 'Zählernummer', document_type_ids: ['contract'] });
		const document = { ...documentOf('completed', 'green'), fields: { [METER]: 'Z-4711' } };
		const fields = [...lookup.fields, meter];
		render(DocumentForm, props({ document, review: null, lookup: { ...lookup, fields } }));
		const other = screen.getByRole('region', { name: m.group_other() });
		const input = within(other).getByRole('textbox', { name: 'Zählernummer' });
		expect((input as HTMLInputElement).value).toBe('Z-4711');
	});

	it('takes a tag in place of the one above it, and offers none above one set', async () => {
		const [house, roof, tax] = [
			tagAt('house', ['Haus']),
			tagAt('roof', ['Haus', 'Dach'], 'house'),
			tagAt('tax', ['Steuer'])
		];
		const tags = [house, roof, tax];
		const document = { ...documentOf('completed', 'green'), tag_ids: [house.id] };
		render(DocumentForm, props({ document, review: null, lookup: lookupOf({ ...lookup, tags }) }));
		const field = globalThis.document.getElementById('doc-tags')!;
		const taken = () =>
			tags
				.map(pathLabel)
				.filter((name) =>
					within(field).queryByRole('button', { name: m.rule_remove_value({ name }) })
				);
		// The popover's checkboxes, found as elements.
		const offered = () => [
			...globalThis.document.querySelectorAll(
				'[data-slot="popover-content"] input[type="checkbox"]'
			)
		];
		expect(taken()).toEqual([pathLabel(house)]);
		await userEvent.click(within(field).getByRole('button', { name: m.field_tag_add() }));
		await waitFor(() => expect(offered()).toHaveLength(3));
		await userEvent.click(offered().find((box) => box.ariaLabel === pathLabel(roof))!);
		expect(taken()).toEqual([pathLabel(roof)]);
		expect(offered().map((box) => box.ariaLabel)).toEqual([pathLabel(roof), pathLabel(tax)]);
	});

	it('confirms a green document a rule put up for review as it is', async () => {
		const onconfirmed = vi.fn();
		const reviews = [ruleReviewOf()];
		const green = { ...documentOf('completed', 'green'), reviews, confirmable: true };
		render(DocumentForm, props({ document: green, review: null, onconfirmed }));
		const box = screen.getByRole('status', { name: m.inbox_group_review() });
		expect(within(box).getByText('Kündigungsfrist endet')).toBeTruthy();
		expect(
			within(box).getByText(
				m.review_rule_meta({ rule: 'Frist', version: '3', since: formatMoment(reviews[0].since) })
			)
		).toBeTruthy();
		await userEvent.click(within(box).getByRole('button', { name: m.review_confirm() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
			accept_suggestions: false
		});
		expect(onconfirmed).toHaveBeenCalledWith('doc-2');
	});

	it('puts off a due resubmission beside the review of its rule, and moves on', async () => {
		const onconfirmed = vi.fn();
		const due = resubmissionOf({ day: serverDay.today() });
		serve({
			...ruleDates(),
			'POST /api/v1/documents/doc-1/resubmission/later': () => ({ resubmission: due, rules: [] })
		});
		const reviews = [
			ruleReviewOf({ text: due.note, rule: 'Wiedervorlage', by_resubmission: true })
		];
		const green = { ...documentOf('completed', 'green'), reviews, resubmission: due };
		render(DocumentForm, props({ document: green, review: null, onconfirmed }));
		const box = screen.getByRole('status', { name: m.inbox_group_review() });
		await userEvent.click(within(box).getByRole('button', { name: m.resubmission_later() }));
		await userEvent.click(await screen.findByRole('button', { name: m.document_resubmit() }));
		await waitFor(() => expect(onconfirmed).toHaveBeenCalledWith('doc-2'));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/resubmission/later')).toEqual({
			day: presetDay('week', serverDay.today()),
			note: due.note
		});
		expect(calls(fetchMock)).not.toContain('POST /api/v1/documents/doc-1/confirm');
	});

	it('leaves the confirming of a yellow document under a rule review to its form', () => {
		const reviews = [ruleReviewOf()];
		render(DocumentForm, props({ document: { ...documentOf('review'), reviews } }));
		const box = screen.getByRole('status', { name: m.inbox_group_review() });
		expect(within(box).getByText('Kündigungsfrist endet')).toBeTruthy();
		expect(within(box).queryByRole('button', { name: m.review_confirm() })).toBeNull();
		expect(within(box).queryByText(m.review_rules_hint())).toBeNull();
	});

	it('does not confirm a green document under a rule review while the form holds changes', async () => {
		const reviews = [ruleReviewOf()];
		const green = { ...documentOf('completed', 'green'), reviews, confirmable: true };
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
		const sent = await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/dry-run');
		expect(sent.fields).toMatchObject({
			[PERIOD]: { start: '2026-11-01', end: '2026-11-30' }
		});
	});

	it('neither saves nor confirms while the date is typed in part', async () => {
		const view = render(
			DocumentForm,
			props({ document: documentOf('completed', 'green'), review: null })
		);
		const date = () => globalThis.document.getElementById('doc-date') as HTMLInputElement;
		const button = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement;
		await userEvent.type(screen.getByLabelText('Notiz', { selector: 'input' }), 'bezahlt');
		await typePartially(date());
		expect(button(m.edit_review()).disabled).toBe(true);
		view.unmount();

		render(DocumentForm, props());
		await typePartially(date());
		expect(button(m.review_confirm()).disabled).toBe(true);
		await fireEvent.submit(button(m.review_confirm()).form as HTMLFormElement);
		expect(fetchMock).not.toHaveBeenCalled();
		await fireEvent.input(date(), { target: { value: '2026-03-13' } });
		await userEvent.click(button(m.review_confirm()));
		const sent = await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm');
		expect(sent.changes).toMatchObject({ document_date: '2026-03-13' });
	});

	it('discards what is typed in part of a date, also where none is stored', async () => {
		const document = { ...documentOf('completed', 'green'), document_date: null };
		render(DocumentForm, props({ document, review: null }));
		const date = () => globalThis.document.getElementById('doc-date') as HTMLInputElement;
		const discard = screen.getByRole('button', { name: m.edit_discard() });
		expect(isOff(discard)).toBe(true);
		await typePartially(date());
		expect(isOff(discard)).toBe(false);
		await userEvent.click(discard);
		expect(date().getAttribute('aria-invalid')).toBeNull();
		expect(isOff(discard)).toBe(true);
		// It keeps the focus: the keyboard goes on from here.
		expect(globalThis.document.activeElement).toBe(discard);
	});

	describe('Enter in a field', () => {
		const title = () => globalThis.document.getElementById('doc-title') as HTMLInputElement;

		it('confirms nothing; ⌘↵ and the button do', async () => {
			const { container } = render(DocumentForm, props());
			for (const field of [
				title(),
				container.querySelector<HTMLElement>('input[type=checkbox]')!
			]) {
				field.focus();
				await userEvent.keyboard('{Enter}');
			}
			await settled();
			expect(fetchMock).not.toHaveBeenCalled();
			title().focus();
			// Pressed, not released: with ⌘ held, a Mac tells nobody that Enter came up.
			await userEvent.keyboard('{Control>}{Enter>}');
			await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm');
			expect(fetchMock).toHaveBeenCalledOnce();
		});

		it('shows what a change does outside the inbox: nothing is saved yet', async () => {
			render(DocumentForm, props({ document: documentOf('completed', 'green'), review: null }));
			await userEvent.type(title(), ' neu{Enter}');
			await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/dry-run');
			expect(await screen.findByRole('button', { name: m.edit_save() })).toBeTruthy();
		});
	});

	describe('what the API refuses', () => {
		const title = () => globalThis.document.getElementById('doc-title') as HTMLInputElement;
		const alerts = () => screen.queryAllByRole('alert').map((alert) => alert.textContent?.trim());

		it('stands at the field that shows it: confirming, making the preview and saving', async () => {
			const errors = [
				{ field: 'title', code: 'input_too_short', params: { min: 1 } },
				{ field: `fields.${NOTE}`, code: 'input_not_text' }
			] satisfies InputError[];
			const expected = [m.reason_input_too_short({ min: '1' }), m.reason_input_not_text()];
			serve({
				'POST /api/v1/documents/doc-1/confirm': () =>
					problem(422, {
						errors: errors.map((error) => ({ ...error, field: `changes.${error.field}` }))
					}),
				'POST /api/v1/documents/doc-1/dry-run': () => problem(422, { errors })
			});
			const view = render(DocumentForm, props());
			await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
			await waitFor(() => expect(alerts()).toEqual(expected));
			expect(title().getAttribute('aria-invalid')).toBe('true');
			view.unmount();

			render(DocumentForm, props({ document: documentOf('completed', 'green'), review: null }));
			await userEvent.type(title(), ' neu');
			await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
			await waitFor(() => expect(alerts()).toEqual(expected));

			// Changed since by another, say: what the preview let through is refused as one saves.
			serve({ 'PATCH /api/v1/documents/doc-1': () => problem(422, { errors }) });
			await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
			const save = await screen.findByRole('button', { name: m.edit_save() });
			expect(title().getAttribute('aria-invalid')).toBeNull();
			await userEvent.click(save);
			await waitFor(() => expect(alerts()).toEqual(expected));
			expect(title().value).toContain(' neu');
		});

		it('names the fields that still need a decision', async () => {
			const open_fields = ['document_date', `field:${NOTE}`];
			serve({ 'POST /api/v1/documents/doc-1/confirm': () => problem(409, { open_fields }) });
			render(DocumentForm, props());
			await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
			const fields = `${m.field_date()}, Notiz`;
			await waitFor(() => expect(alerts()).toEqual([m.review_open_fields({ fields })]));
		});

		it('stands above the buttons, with its name, where no field shows it', async () => {
			serve({
				'POST /api/v1/documents/doc-1/confirm': () =>
					problem(422, {
						errors: [
							{ field: 'changes.title', code: 'input_too_short', params: { min: 1 } },
							{ field: 'changes.tag_ids', code: 'input_too_many', params: { max: 50 } }
						]
					})
			});
			render(DocumentForm, props());
			await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
			await waitFor(() =>
				expect(alerts()).toEqual([
					m.reason_input_too_short({ min: '1' }),
					`${m.field_tags()}: ${m.reason_input_too_many({ max: '50' })}`
				])
			);
			// It goes with what one discards.
			await userEvent.click(screen.getByRole('button', { name: m.review_reset() }));
			expect(alerts()).toEqual([]);
			expect(title().getAttribute('aria-invalid')).toBeNull();
		});

		it('stands above the buttons where a failed step cannot be repeated', async () => {
			serve({
				'POST /api/v1/documents/doc-1/retry': () => problem(409, { detail: 'is being processed' })
			});
			render(DocumentForm, props({ document: documentOf('failed', 'red'), review: UNREADABLE }));
			await userEvent.click(screen.getByRole('button', { name: m.retry_node() }));
			await waitFor(() => expect(alerts()).toEqual(['is being processed']));
		});
	});

	describe('the filing box', () => {
		const household = householdOf(lookup);
		const waitingOn = (reason: string, changes: Parameters<typeof openCheck>[2] = {}) =>
			reviewOf({ open: [openNode('judge', 'space', [openCheck('space', reason, changes)])] });
		const suggesting = waitingOn('suggests another space, which shows it to more people', {
			suggestion: HOME,
			candidates: [candidateOf(HOME, 'a shared space', [sourceOf('signal_llm')])]
		});
		const handingOver = waitingOn('suggests another space, which shows it to more people', {
			suggestion: ERIKAS,
			candidates: [
				candidateOf(
					ERIKAS,
					"another user's personal space",
					[sourceOf('signal_llm', { recipient: true })],
					{ contradicted: true }
				),
				candidateOf(
					JOHNS,
					"the uploader's personal space",
					[sourceOf('signal_neighbours', { votes: 5, found: 5 })],
					{ contradicted: true }
				)
			]
		});
		const disagreeing = waitingOn('the signals name different spaces', {
			unseen_by: [ERIKA],
			candidates: [
				candidateOf(HOME, 'a shared space', [sourceOf('signal_llm')], { contradicted: true }),
				candidateOf(
					JOHNS,
					"the uploader's personal space",
					[
						sourceOf('signal_neighbours', { votes: 4, found: 5 }),
						sourceOf('signal_classifier', { names: false, score: 0.61 })
					],
					{ contradicted: true }
				)
			]
		});
		const mine = (lane: Document['lane'] = 'yellow') => ({
			...documentOf('review', lane),
			space_id: JOHNS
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
			expect(within(option.closest('label')!).getByText(m.filing_suggested())).toBeTruthy();
			expect(screen.getAllByText(m.filing_suggested())).toHaveLength(1);
			expect(screen.getByText(m.filing_new_readers({ names: 'Jane Doe' }))).toBeTruthy();
			expect(screen.getByTestId('filing-hint').textContent).toContain(
				m.filing_hint_move_readers({ space: 'Haushalt', names: 'Jane Doe' })
			);
			await userEvent.click(confirmButton());
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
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
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
				changes: {},
				accept_suggestions: false
			});
		});

		it('keeps the choice when the document changes meanwhile', async () => {
			const view = render(
				DocumentForm,
				props({ document: mine(), review: suggesting, lookup: household })
			);
			const stay = m.filing_stay({ space: m.space_personal() });
			await userEvent.click(radio(stay));
			await view.rerender({ document: { ...mine(), contact_id: CONTACT } });
			expect((radio(stay) as HTMLInputElement).checked).toBe(true);
		});

		it('holds nothing of the choice once the space is settled', async () => {
			const view = render(
				DocumentForm,
				props({ document: mine(), review: suggesting, lookup: household })
			);
			await userEvent.click(radio(m.filing_stay({ space: m.space_personal() })));
			await view.rerender({ document: mine('green'), review: null });
			expect(leave(new URL('http://lekto/ui/inbox'))).toBe(false);
		});

		it('suggests the hand-over with what speaks for it, and warns above "Confirm"', async () => {
			serve({
				'POST /api/v1/documents/doc-1/confirm': () => ({ id: 'doc-1', access: null })
			});
			const success = vi.spyOn(toast, 'success');
			render(
				DocumentForm,
				props({ document: mine(), review: handingOver, lookup: household, next: null })
			);
			expect(screen.getByText(m.filing_lead_hand_over({ name: 'Jane Doe' }))).toBeTruthy();
			expect((radio(m.move_hand_over({ name: 'Jane Doe' })) as HTMLInputElement).checked).toBe(
				true
			);
			expect(screen.getByText(m.filing_chip_recipient({ name: 'Jane Doe' }))).toBeTruthy();
			expect(screen.getByText(m.candidate_neighbours({ votes: 5, found: 5 }))).toBeTruthy();
			expect(
				screen.getByText(
					`${m.filing_hand_over_gone()} ${m.filing_hand_over_new({ name: 'Jane Doe' })}`
				)
			).toBeTruthy();
			expect(screen.getByTestId('filing-hint').textContent).toContain(
				m.filing_hint_hand_over({ name: 'Jane Doe' })
			);
			await userEvent.click(confirmButton());
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toMatchObject({
				accept_suggestions: true
			});
			await waitFor(() =>
				expect(success).toHaveBeenCalledWith(m.move_handed_over({ name: 'Jane Doe' }))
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
				m.space_named_unseen({ names: 'Jane Doe' })
			);
			expect(screen.getByTestId('filing-hint').textContent).toContain(m.filing_choose_first());
			expect(confirmButton().disabled).toBe(true);
			await userEvent.click(radio(m.filing_move({ space: 'Haushalt' })));
			expect(confirmButton().disabled).toBe(false);
			await userEvent.click(confirmButton());
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
				changes: {},
				accept_suggestions: false,
				space_id: HOME
			});
		});

		it('confirms a document whose rules could not file it, once the person chose', async () => {
			ok();
			const waiting = reviewOf({
				open: [openNode('file', 'space', [openCheck('space', 'no write access')])]
			});
			render(
				DocumentForm,
				props({ document: documentOf('completed'), review: waiting, next: null })
			);
			expect(confirmButton().disabled).toBe(true);
			await userEvent.click(radio(m.filing_stay({ space: 'Haushalt' })));
			await userEvent.click(confirmButton());
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
				changes: {},
				accept_suggestions: false
			});
		});

		it('confirms the space also where another step failed', async () => {
			const failed = reviewOf({ open: [...UNREADABLE.open, ...suggesting.open] });
			render(DocumentForm, props({ document: mine('red'), review: failed, lookup: household }));
			await userEvent.click(confirmButton());
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
				changes: {},
				accept_suggestions: true
			});
		});

		it('chooses the suggestion of a second open check, as the line says it', () => {
			const [rules] = waitingOn('no write access').open;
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
				'POST /api/v1/documents/doc-1/confirm': () => ({ id: 'doc-1', access: null })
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
				m.filing_hint_hand_over({ name: 'Jane Doe' })
			);
			await userEvent.click(confirmButton());
			await waitFor(() => expect(onconfirmed).toHaveBeenCalledWith(null));
			expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toMatchObject({
				space_id: ERIKAS
			});
			expect(success).toHaveBeenCalledWith(m.move_handed_over({ name: 'Jane Doe' }));
		});

		it('shows where a settled document lies, who sees it, and moves it on request', async () => {
			const onmove = vi.fn();
			const decided = {
				...documentOf('completed', 'green'),
				space_id: HOME,
				space_confirmed_at: '2026-10-22T09:50:00Z'
			};
			render(DocumentForm, props({ document: decided, review: null, lookup: household, onmove }));
			const calm = screen.getByTestId('filing-calm');
			expect(within(calm).getByText('Haushalt')).toBeTruthy();
			expect(within(calm).getByText(m.filing_you_edit())).toBeTruthy();
			expect(within(calm).getByText(m.filing_member_read({ name: 'Jane Doe' }))).toBeTruthy();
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
			const decided = { ...documentOf('completed', 'green'), space_id: HOME };
			render(
				DocumentForm,
				props({ document: decided, review: null, lookup: alone, onmove: vi.fn() })
			);
			const calm = screen.getByTestId('filing-calm');
			const move = within(calm).getByRole('button', { name: m.filing_move_action() });
			expect((move as HTMLButtonElement).disabled).toBe(true);
		});

		it('says that Lekto filed a document nobody decided on, and tells the box its lane', () => {
			const running = documentOf('processing', null);
			render(DocumentForm, props({ document: running, review: null, lookup: household }));
			const calm = screen.getByTestId('filing-calm');
			expect(within(calm).getByText(m.filing_member_read_later({ name: 'Jane Doe' }))).toBeTruthy();
			expect(within(calm).getByText(m.filing_decided_lekto())).toBeTruthy();
		});

		it('warns on a green document that someone it names does not see it where it lies', () => {
			const settled = reviewOf({
				nodes: [
					nodeReviewOf('judge', [
						checkOf('space', {
							reason: 'names someone who would not see it there',
							unseen_by: [ERIKA]
						})
					])
				]
			});
			render(DocumentForm, props({ document: mine('green'), review: settled, lookup: household }));
			expect(screen.getByTestId('filing-unseen').textContent).toContain(
				m.space_named_unseen({ names: 'Jane Doe' })
			);
		});
	});

	it('lets a failed document with nothing to decide be changed instead of confirmed', () => {
		render(DocumentForm, props({ document: documentOf('failed', 'red'), review: UNREADABLE }));
		expect(screen.getByText('the PDF is damaged')).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.review_confirm() })).toBeNull();
		expect(screen.getByRole('button', { name: m.edit_review() })).toBeTruthy();
	});

	it('lets a person classify a red document Lekto recognised nothing in, with no retry', async () => {
		// Repeating the judge with the same signals fails again.
		const nothing = reviewOf({
			open: [
				openNode(
					'judge',
					'nothing recognised: no contact, document type or date',
					['contact', 'document_type', 'document_date'].map((field) =>
						openCheck(field, 'none', { confidence: 0 })
					),
					{ outcome: 'failed', reasons: [{ code: 'nothing_recognised', params: {} }] }
				)
			]
		});
		render(
			DocumentForm,
			props({ document: documentOf('failed', 'red'), review: nothing, next: null })
		);
		expect(screen.queryByRole('button', { name: m.retry_node() })).toBeNull();
		await choose(userEvent, screen.getByRole('combobox', { name: m.field_contact() }), CONTACT);
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
			changes: { contact_id: CONTACT, document_type_id: INVOICE, document_date: '2026-03-12' },
			accept_suggestions: false
		});
	});

	it('offers to take in a file whose twin in the trash the person cannot see, not to repeat it', () => {
		const held = reviewOf({
			open: [
				openNode('receive', 'its file lies in the trash', [], {
					outcome: 'failed',
					reasons: [{ code: 'file_in_trash_unseen', params: {} }]
				})
			]
		});
		render(DocumentForm, props({ document: documentOf('failed', 'red'), review: held }));
		expect(screen.getByText(m.trash_held_unseen())).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.retry_node() })).toBeNull();
	});

	it('offers to repeat a failed node that leaves nothing to decide', () => {
		render(DocumentForm, props({ document: documentOf('failed', 'red'), review: UNREADABLE }));
		expect(screen.getByRole('button', { name: m.retry_node() })).toBeTruthy();
	});

	it('after a corrected type leaves the fields and where processing resumes to the API', async () => {
		const OTHER = '0199a6c4-0000-7000-8000-0000000000e2';
		const typed = reviewOf({
			open: [
				openNode('fields', 'note', [openCheck(`field:${NOTE}`, 'x', { suggestion: 'bezahlt' })])
			]
		});
		const withOther = {
			...lookup,
			documentTypes: [...lookup.documentTypes, named(OTHER, 'Vertrag')]
		};
		render(DocumentForm, props({ review: typed, lookup: withOther, next: null }));
		await choose(userEvent, screen.getByRole('combobox', { name: m.field_document_type() }), OTHER);
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
			changes: { document_type_id: OTHER, fields: { [NOTE]: 'bezahlt' } },
			accept_suggestions: false
		});
	});

	it('sends nothing typed into a field the corrected type does not have', async () => {
		const OTHER = '0199a6c4-0000-7000-8000-0000000000e2';
		const withOther = {
			...lookup,
			documentTypes: [...lookup.documentTypes, named(OTHER, 'Vertrag')]
		};
		const document = { ...documentOf('completed', 'green'), fields: {} };
		render(DocumentForm, props({ document, review: null, lookup: withOther }));
		const number = () =>
			screen.queryByLabelText('Rechnungsnummer', { exact: false, selector: 'input' });
		await fireEvent.input(number()!, { target: { value: 'R-9' } });
		await choose(userEvent, screen.getByRole('combobox', { name: m.field_document_type() }), OTHER);
		expect(number()).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/dry-run')).toEqual({
			document_type_id: OTHER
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
		const typed = reviewOf({
			open: [openNode('apply_rules', 'set by hand', [openCheck(`field:${ASN}`, 'set by hand')])]
		});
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
		const sent = await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm');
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
	};
	/** `filed` at the bank, without a topic. */
	const bank = { ...filed, contact_id: BANK, topic_id: null };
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
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/dry-run')).toEqual({
			contact_id: BANK,
			topic_id: WORK
		});
		await userEvent.click(await screen.findByRole('button', { name: m.cancel() }));
		await left('dialog');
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
		const unknown = { ...filed, contact_id: null, topic_id: null };
		const view = render(DocumentForm, props({ document: unknown, lookup: plain, review: null }));
		expect(field()).toBeNull();
		await choose(userEvent, select(m.field_contact()), PLAIN);
		expect(field()).toBeNull();
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(field()).not.toBeNull();
		view.unmount();
		// A topic its contact no longer has stays in view.
		const left = { ...filed, contact_id: PLAIN, topic_id: WORK };
		render(DocumentForm, props({ document: left, lookup: plain, review: null }));
		expect(topicName()).toBe('Arbeit');
	});

	it('offers an admin, too, only the topics of the chosen contact', async () => {
		signIn('admin', { id: OWNER, username: 'admin' });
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
		const suggested = reviewOf({
			nodes: [
				nodeReviewOf('judge', [
					checkOf('topic', {
						reason: 'only one signal names it',
						suggestion: WORK,
						candidates: [candidateOf(WORK, 'Arbeit', [sourceOf('signal_llm')])]
					})
				])
			]
		});
		const empty = { ...filed, topic_id: null };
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
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		await userEvent.click(await screen.findByRole('button', { name: m.cancel() }));
		await left('dialog');
		return sentTo(fetchMock, 'POST /api/v1/documents/doc-1/dry-run');
	};

	it('leaves a topic the next contact does not enable to the API to clear', async () => {
		render(DocumentForm, props({ document: filed, lookup: topics, review: null }));
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(topicName()).toBe('');
		// Cleared by the contact, not by the person: no decision on the topic is sent.
		expect(await sentPatch()).toEqual({ contact_id: BANK });
	});

	it('keeps a topic the next contact enables, unless the person clears it', async () => {
		const working = { ...filed, topic_id: WORK };
		render(DocumentForm, props({ document: working, lookup: topics, review: null }));
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(topicName()).toBe('Arbeit');
		expect(await sentPatch()).toEqual({ contact_id: BANK });
		await clearTopic('Arbeit');
		expect(await sentPatch()).toEqual({ contact_id: BANK, topic_id: null });
	});

	it('sends the topic the document has again where the new contact does not enable it', async () => {
		signIn('user', { id: OWNER, roles: ['manage:contacts'] });
		const candidates = [candidateOf(HEALTH, 'Krankenversicherung', [sourceOf('signal_llm')])];
		const named = reviewOf({
			nodes: [nodeReviewOf('judge', [checkOf('topic', { candidates })])]
		});
		render(DocumentForm, props({ document: filed, lookup: topics, review: named }));
		await choose(userEvent, select(m.field_contact()), BANK);
		expect(topicName()).toBe('');
		await userEvent.click(
			within(topicCard()).getByRole('button', {
				name: m.candidate_pick({ name: 'Krankenversicherung' })
			})
		);
		// Saving enables it there; without it the API would clear the topic.
		expect(screen.getByText(m.topic_enables_hint())).toBeTruthy();
		expect(await sentPatch()).toEqual({ contact_id: BANK, topic_id: HEALTH });
	});

	it('lets an admin create a topic named as searched in its dialog; saving enables it at the contact', async () => {
		signIn('admin', { id: OWNER, username: 'admin' });
		const DENTAL = '0199a6c4-0000-7000-8000-0000000000b9';
		serve({ 'PATCH /api/v1/documents/doc-1': () => changedOf({ ...bank, topic_id: DENTAL }) });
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
		// One save, one change sent.
		await settled(fetchMock);
		expect(calls(fetchMock).filter((call) => call.startsWith('PATCH '))).toHaveLength(1);
	});

	it('leaves the way the page says when the rules file the document out of reach, else to the list', async () => {
		signIn('admin', { id: OWNER, username: 'admin' });
		// The answer of a save that took the document away: its id, and no access.
		serve({ 'PATCH /api/v1/documents/doc-1': () => ({ id: bank.id, access: null }) });
		const onleave = vi.fn();
		const onsaved = vi.fn();
		vi.mocked(goto).mockClear();
		const saved = props({ document: bank, lookup: topics, review: null, onsaved });
		const saveTopic = async () => {
			await chooseTopic('Arbeit');
			await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
			await userEvent.click(await screen.findByRole('button', { name: m.edit_save() }));
		};
		const view = render(DocumentForm, { ...saved, onleave });
		await saveTopic();
		await waitFor(() => expect(onleave).toHaveBeenCalledOnce());
		// Not to the list without its place.
		expect(goto).not.toHaveBeenCalled();
		view.unmount();

		render(DocumentForm, saved);
		await saveTopic();
		await waitFor(() => expect(goto).toHaveBeenCalledExactlyOnceWith('/ui/documents'));
		expect(onsaved).not.toHaveBeenCalled();
	});

	it('lets an admin create a contact or type named as searched in its dialog, chosen after', async () => {
		signIn('admin', { id: OWNER, username: 'admin' });
		const BAKERY = '0199a6c4-0000-7000-8000-0000000000c9';
		const REMINDER = '0199a6c4-0000-7000-8000-0000000000e9';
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
		const stranger = { ...filed, contact_id: BANK, topic_id: HEALTH };
		const asked = reviewOf({
			open: [openNode('apply_rules', 'topic', [openCheck('topic', 'unsure', { confidence: 0 })])]
		});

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
					document: { ...stranger, lane: 'yellow', confirmable: true },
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
		const conflict = reviewOf({
			open: [
				openNode('apply_rules', 'topic', [
					openCheck('topic', 'rules set different values', { confidence: 0, suggestion: WORK })
				])
			]
		});
		const waiting = { ...documentOf('review'), contact_id: CONTACT, topic_id: null };
		render(DocumentForm, props({ document: waiting, lookup: topics, review: conflict }));
		const card = topicCard();
		expect(within(card).getByText('rules set different values')).toBeTruthy();
		expect(within(card).queryByText(m.source_none())).toBeNull();
		expect(topicName()).toBe('Arbeit');
		await clearTopic('Arbeit');
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
			changes: { topic_id: null },
			accept_suggestions: false
		});
	});
});

describe('a document that changes while the person types', () => {
	const PERIOD = '0199a6c4-0000-7000-8000-0000000000f3';
	const WORK = '0199a6c4-0000-7000-8000-0000000000b1';
	const green = documentOf('completed', 'green');
	const title = () => globalThis.document.getElementById('doc-title') as HTMLInputElement;
	const typeTitle = (value: string) => fireEvent.input(title(), { target: { value } });
	const contact = () => screen.getByRole('combobox', { name: m.field_contact() });
	const group = (name: string) => screen.getAllByRole('group', { name })[0];
	const dryRun = async () => {
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		return sentTo(fetchMock, 'POST /api/v1/documents/doc-1/dry-run');
	};

	it('sends what the person changed, and nothing of what changed meanwhile', async () => {
		const view = render(DocumentForm, props({ document: green, review: null }));
		await typeTitle('Strom');
		await view.rerender({
			document: {
				...green,
				title: 'Stromrechnung',
				contact_id: CONTACT,
				document_date: '2026-04-01',
				tag_ids: ['tag-1'],
				fields: { ...green.fields, [NOTE]: 'bezahlt' }
			}
		});
		expect(title().value).toBe('Strom');
		expect(selectedValue(contact())).toBe(CONTACT);
		expect(await dryRun()).toEqual({ title: 'Strom' });
	});

	it('confirms without taking back what processing found meanwhile', async () => {
		const running = { ...documentOf('processing'), lane: null, fields: {} };
		const view = render(DocumentForm, props({ document: running, review: null }));
		await typeTitle('Strom');
		// It waits for the contact now, and has a date and a number.
		await view.rerender({
			document: {
				...documentOf('review'),
				document_date: '2026-04-01',
				fields: { [NUMBER]: 'R-7' }
			},
			review
		});
		await userEvent.click(screen.getByRole('button', { name: m.review_confirm() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/documents/doc-1/confirm')).toEqual({
			changes: { title: 'Strom', contact_id: CONTACT },
			accept_suggestions: false
		});
	});

	it('keeps the person’s value in a field both changed, and names the new one there', async () => {
		const view = render(DocumentForm, props({ document: green, review: null }));
		await choose(userEvent, contact(), BANK);
		await view.rerender({
			document: { ...green, contact_id: CONTACT, document_type_id: null }
		});
		const told = m.field_changed_meanwhile({ value: 'Stadtwerke Musterstadt' });
		expect(selectedValue(contact())).toBe(BANK);
		const hint = within(group(m.field_contact())).getByText(told).closest('p')!;
		expect(group(m.field_contact()).getAttribute('aria-describedby')).toBe(hint.id);
		// The type nobody touched follows, without a word.
		expect(selectedValue(screen.getByRole('combobox', { name: m.field_document_type() }))).toBe('');
		expect(
			within(group(m.field_document_type())).queryByText(
				m.field_changed_meanwhile({ value: m.value_unset() })
			)
		).toBeNull();
		// It stays while the person goes on, also after the next event, until both say the same.
		await typeTitle('Strom');
		await view.rerender({ document: { ...green, contact_id: CONTACT, document_type_id: null } });
		expect(screen.getByText(told)).toBeTruthy();
		await choose(userEvent, contact(), CONTACT);
		expect(screen.queryByText(told)).toBeNull();
	});

	it('says nothing where the new value is what the person chose', async () => {
		const view = render(DocumentForm, props({ document: green, review: null }));
		await choose(userEvent, contact(), BANK);
		await view.rerender({ document: { ...green, contact_id: BANK } });
		await choose(userEvent, contact(), CONTACT);
		expect(screen.queryByText(m.field_changed_meanwhile({ value: 'Muster Bank' }))).toBeNull();
	});

	it('says so where the value the person changed is gone', async () => {
		const view = render(DocumentForm, props({ document: green, review: null }));
		const number = screen.getByLabelText('Rechnungsnummer', { exact: false, selector: 'input' });
		await fireEvent.input(number, { target: { value: 'R-8' } });
		await view.rerender({ document: { ...green, fields: {} } });
		expect((number as HTMLInputElement).value).toBe('R-8');
		expect(screen.getByText(m.field_changed_meanwhile({ value: m.value_unset() }))).toBeTruthy();
	});

	it('discards back to the document as it is now', async () => {
		const view = render(DocumentForm, props({ document: green, review: null }));
		await choose(userEvent, contact(), BANK);
		await view.rerender({ document: { ...green, contact_id: CONTACT } });
		await userEvent.click(screen.getByRole('button', { name: m.edit_discard() }));
		expect(selectedValue(contact())).toBe(CONTACT);
		expect(
			screen.queryByText(m.field_changed_meanwhile({ value: 'Stadtwerke Musterstadt' }))
		).toBeNull();
	});

	it('leaves the topic of the document’s contact with that contact', async () => {
		const topics = lookupOf({
			...lookup,
			contacts: [
				{ ...named(CONTACT, 'Stadtwerke Musterstadt'), topic_ids: [WORK] },
				named(BANK, 'Muster Bank')
			],
			tags: [tagOf({ id: WORK, name: 'Arbeit', scope: 'topic' })]
		});
		const view = render(DocumentForm, props({ document: green, review: null, lookup: topics }));
		await choose(userEvent, contact(), BANK);
		await view.rerender({ document: { ...green, contact_id: CONTACT, topic_id: WORK } });
		expect(await dryRun()).toEqual({ contact_id: BANK });
	});

	it('gives a field made meanwhile its input, with the value it has', async () => {
		const MADE = '0199a6c4-0000-7000-8000-0000000000f4';
		const stored = { ...green, fields: { ...green.fields, [MADE]: 'da' } };
		const view = render(DocumentForm, props({ document: stored, review: null }));
		await typeTitle('Strom');
		await view.rerender({
			lookup: lookupOf({ ...lookup, fields: [...lookup.fields, { id: MADE, name: 'Neu' }] })
		});
		expect((within(group('Neu')).getByRole('textbox') as HTMLInputElement).value).toBe('da');
		expect(await dryRun()).toEqual({ title: 'Strom' });
	});

	it('takes the stored value of a field Lekto no longer computes', async () => {
		const note = (assignment: 'template' | 'manual') =>
			lookupOf({
				...lookup,
				fields: lookup.fields.map((field) => (field.id === NOTE ? { ...field, assignment } : field))
			});
		const noted = (value: string) => ({ ...green, fields: { ...green.fields, [NOTE]: value } });
		const view = render(DocumentForm, props({ document: noted('eins'), review: null }));
		await view.rerender({ lookup: note('template') });
		await view.rerender({ document: noted('zwei') });
		await view.rerender({ lookup: note('manual') });
		const input = within(group('Notiz')).getByRole('textbox') as HTMLInputElement;
		expect(input.value).toBe('zwei');
	});

	it('keeps a period it cannot read, and asks before it is lost', async () => {
		const withPeriod = lookupOf({
			...lookup,
			fields: [...lookup.fields, { id: PERIOD, name: 'Bezugszeitraum', data_type: 'period' }]
		});
		const view = render(DocumentForm, props({ document: green, review: null, lookup: withPeriod }));
		const notation = screen.getByLabelText(m.field_period_notation()) as HTMLInputElement;
		await fireEvent.input(notation, { target: { value: '2026-1' } });
		await view.rerender({ document: { ...green, contact_id: CONTACT } });
		expect(notation.value).toBe('2026-1');
		expect(selectedValue(contact())).toBe(CONTACT);
		expect(
			leave(new URL('http://lekto/ui/inbox'), {
				from: { url: new URL('http://lekto/ui/documents/doc-1') }
			})
		).toBe(true);
	});

	it('takes blanks at the ends of a stored text for no change', async () => {
		render(
			DocumentForm,
			props({ document: { ...green, fields: { ...green.fields, [NOTE]: ' bar ' } }, review: null })
		);
		const button = screen.getByRole('button', { name: m.edit_review() }) as HTMLButtonElement;
		expect(button.disabled).toBe(true);
		await typeTitle('Strom');
		expect(await dryRun()).toEqual({ title: 'Strom' });
	});
});

describe('leaving the form', () => {
	/** Whether going from the document to `to` is held back. */
	const heldBack = (to: string) =>
		leave(new URL(to, 'http://lekto'), {
			from: { url: new URL('http://lekto/ui/documents/doc-1') }
		});

	it('asks nothing for the suggestions it starts with, only for what the person changed', async () => {
		render(DocumentForm, props());
		// The open contact starts with the model's suggestion: no change of the person's.
		expect(selectedValue(screen.getByRole('combobox', { name: m.field_contact() }))).toBe(CONTACT);
		expect(heldBack('/ui/inbox')).toBe(false);
		await userEvent.type(globalThis.document.getElementById('doc-title')!, ' neu');
		expect(heldBack('/ui/inbox')).toBe(true);
		// Another pane of the same document hides the form and keeps it; another tab does not.
		expect(heldBack('/ui/documents/doc-1?left=text&right=form')).toBe(false);
		expect(heldBack('/ui/documents/doc-1?tab=properties')).toBe(true);
	});

	it('asks again for what the person changes after they saved', async () => {
		const green = documentOf('completed', 'green');
		serve({ 'PATCH /api/v1/documents/doc-1': () => changedOf({ ...green, title: 'Strom' }) });
		const view = render(
			DocumentForm,
			props({
				document: green,
				review: null,
				onsaved: (saved: Document) => void view.rerender({ document: saved })
			})
		);
		const title = globalThis.document.getElementById('doc-title') as HTMLInputElement;
		await fireEvent.input(title, { target: { value: 'Strom' } });
		await userEvent.click(screen.getByRole('button', { name: m.edit_review() }));
		await userEvent.click(await screen.findByRole('button', { name: m.edit_save() }));
		expect(await sentTo(fetchMock, 'PATCH /api/v1/documents/doc-1')).toEqual({ title: 'Strom' });
		await settled();
		expect(heldBack('/ui/inbox')).toBe(false);
		await fireEvent.input(title, { target: { value: 'Strom 2026' } });
		expect(heldBack('/ui/inbox')).toBe(true);
	});

	describe('while an answer is on its way', () => {
		const title = () => globalThis.document.getElementById('doc-title') as HTMLInputElement;
		const type = (value: string) => fireEvent.input(title(), { target: { value } });
		const press = (name: string) => userEvent.click(screen.getByRole('button', { name }));
		const green = documentOf('completed', 'green');

		const CONFIRM = 'POST /api/v1/documents/doc-1/confirm';

		it('keeps what is typed while the preview is made, unsaved, also after saving', async () => {
			const slow = held();
			serve({ 'POST /api/v1/documents/doc-1/dry-run': slow.route });
			const saved = changedOf({ ...green, title: 'Strom' });
			const patch = vi.fn(() => saved);
			const view = render(
				DocumentForm,
				props({
					document: green,
					review: null,
					onsaved: (document: Document) => void view.rerender({ document })
				})
			);
			await type('Strom');
			await press(m.edit_review());
			// Nothing is saved yet: leaving now loses it.
			expect(heldBack('/ui/inbox')).toBe(true);
			await type('Strom 2026');
			slow.answer(NOTHING);
			const save = await screen.findByRole('button', { name: m.edit_save() });
			serve({ 'PATCH /api/v1/documents/doc-1': patch });
			await userEvent.click(save);
			expect(await sentTo(fetchMock, 'PATCH /api/v1/documents/doc-1')).toEqual({ title: 'Strom' });
			await settled();
			expect(title().value).toBe('Strom 2026');
			expect(screen.queryByText(m.field_changed_meanwhile({ value: 'Strom' }))).toBeNull();
			expect(heldBack('/ui/inbox')).toBe(true);
			await type('Strom');
			expect(heldBack('/ui/inbox')).toBe(false);
		});

		it('counts nothing as typed that was read anew while it is confirmed', async () => {
			const slow = held();
			serve({ [CONFIRM]: slow.route });
			const onconfirmed = vi.fn();
			const view = render(DocumentForm, props({ onconfirmed }));
			await type('Strom');
			await press(m.review_confirm());
			// An event of something else, the title not yet stored; then the one of confirming comes
			// before the answer: a rule gave the document a date.
			await view.rerender({ document: { ...documentOf('review') } });
			expect(heldBack('/ui/inbox')).toBe(false);
			const confirmed = {
				...green,
				contact_id: CONTACT,
				title: 'Strom',
				document_date: '2026-04-01'
			};
			await view.rerender({ document: confirmed, review: null });
			expect(title().value).toBe('Strom');
			expect(heldBack('/ui/inbox')).toBe(false);
			slow.answer(confirmed);
			await waitFor(() => expect(onconfirmed).toHaveBeenCalledOnce());
			expect(heldBack('/ui/documents/doc-2')).toBe(false);
		});

		it('shows what a rule set on saving, in a field read anew behind the open preview too', async () => {
			const at = (number: string) => ({ ...green, fields: { ...green.fields, [NUMBER]: number } });
			serve({
				'POST /api/v1/documents/doc-1/dry-run': () => NOTHING,
				'PATCH /api/v1/documents/doc-1': () => changedOf({ ...at('R-9'), title: 'Strom' })
			});
			const view = render(
				DocumentForm,
				props({
					document: green,
					review: null,
					onsaved: (document: Document) => void view.rerender({ document })
				})
			);
			await type('Strom');
			await press(m.edit_review());
			const save = await screen.findByRole('button', { name: m.edit_save() });
			await view.rerender({ document: at('R-8') });
			await userEvent.click(save);
			await settled();
			await waitFor(() => expect(title().value).toBe('Strom'));
			expect(
				screen.getByLabelText('Rechnungsnummer', { exact: false, selector: 'input' })
			).toHaveProperty('value', 'R-9');
			expect(heldBack('/ui/inbox')).toBe(false);
		});

		it.each([
			['something', 'Strom 2026', true],
			['nothing', 'Strom', false]
		])(
			'asks while confirming and after it only for what is typed since (%s)',
			async (_what, since, asks) => {
				const slow = held();
				serve({ [CONFIRM]: slow.route });
				const onconfirmed = vi.fn();
				render(DocumentForm, props({ onconfirmed }));
				await type('Strom');
				await press(m.review_confirm());
				expect(heldBack('/ui/inbox')).toBe(false);
				await type(since);
				expect(heldBack('/ui/inbox')).toBe(asks);
				slow.answer(green);
				await waitFor(() => expect(onconfirmed).toHaveBeenCalledExactlyOnceWith('doc-2'));
				// Going on to the next document asks as well.
				expect(heldBack('/ui/documents/doc-2')).toBe(asks);
				expect(title().value).toBe(since);
			}
		);

		it('holds everything back again when confirming fails', async () => {
			const slow = held();
			serve({ [CONFIRM]: slow.route });
			render(DocumentForm, props());
			await type('Strom');
			await press(m.review_confirm());
			expect(heldBack('/ui/inbox')).toBe(false);
			slow.answer(problem(409, { detail: 'is being processed' }));
			await screen.findByText('is being processed');
			expect(heldBack('/ui/inbox')).toBe(true);
		});

		it('takes nobody back who has left, and says there what became of it', async () => {
			const success = vi.spyOn(toast, 'success');
			const failure = vi.spyOn(toast, 'error');
			onTestFinished(() => {
				success.mockRestore();
				failure.mockRestore();
			});
			const onconfirmed = vi.fn();
			for (const answer of [green, problem(409, { detail: 'is being processed' })]) {
				const slow = held();
				serve({ [CONFIRM]: slow.route });
				const view = render(DocumentForm, props({ onconfirmed }));
				await press(m.review_confirm());
				view.unmount();
				slow.answer(answer);
				await settled(fetchMock);
			}
			expect(onconfirmed).not.toHaveBeenCalled();
			expect(success).toHaveBeenCalledExactlyOnceWith(m.review_confirmed());
			expect(failure).toHaveBeenCalledExactlyOnceWith('is being processed');
		});

		const due = resubmissionOf({ day: serverDay.today() });
		it.each([
			{
				what: 'a green one was confirmed',
				call: CONFIRM,
				answer: green,
				act: () => press(m.review_confirm())
			},
			{
				what: 'it was put off',
				call: 'POST /api/v1/documents/doc-1/resubmission/later',
				answer: { resubmission: due, rules: [] },
				act: async () => {
					await press(m.resubmission_later());
					await userEvent.click(await screen.findByRole('button', { name: m.document_resubmit() }));
				}
			},
			{
				what: 'a change took it out of reach',
				call: 'PATCH /api/v1/documents/doc-1',
				answer: { id: 'doc-1', access: null },
				act: async () => {
					await type('Strom');
					await press(m.edit_review());
					await userEvent.click(await screen.findByRole('button', { name: m.edit_save() }));
				}
			}
		])('leads nobody on who left while $what', async ({ call, answer, act }) => {
			const slow = held();
			serve({
				...ruleDates(),
				'POST /api/v1/documents/doc-1/dry-run': () => NOTHING,
				[call]: slow.route
			});
			const led = { onconfirmed: vi.fn(), onleave: vi.fn(), onsaved: vi.fn() };
			const reviews = [ruleReviewOf({ rule: 'Wiedervorlage', by_resubmission: true })];
			const document = { ...green, reviews, resubmission: due, confirmable: true };
			const view = render(DocumentForm, props({ document, review: null, ...led }));
			await act();
			await waitFor(() => expect(slow.asked).toBe(1));
			view.unmount();
			slow.answer(answer);
			await settled(fetchMock);
			for (const lead of Object.values(led)) expect(lead).not.toHaveBeenCalled();
		});
	});
});

describe('proposals of the document', () => {
	afterEach(() => events.stop());
	const unknown = reviewOf({
		open: [openNode('judge', 'contact', [proposed('contact', 'Muster Netz')])]
	});

	it('loads the master data again once somebody made what was proposed', async () => {
		const saved = vi.spyOn(masterDataDialogs, 'saved');
		const open = proposalOf({ id: 'p-1', name: 'Muster Netz', status: 'open' });
		const rejected = { ...open, status: 'rejected' as const, decided_by: 'u-x' };
		const done = { ...open, status: 'done' as const, decided_by: 'u-x', made_id: BANK };
		serve({
			'GET /api/v1/proposals': inTurn(
				() => [open],
				() => [rejected],
				() => [open],
				() => [done]
			)
		});
		const send = streamEvents();
		render(DocumentForm, props({ review: unknown }));
		const card = screen.getByRole('group', { name: m.field_contact() });
		const changed = async (state: string) => {
			send('proposal.changed', { proposal_id: 'p-1', proposal_kind: 'contact' });
			await within(card).findByText(state);
		};
		await within(card).findByText(m.proposal_state_open());
		await changed(m.proposal_state_rejected());
		await changed(m.proposal_state_open());
		expect(saved).not.toHaveBeenCalled();
		send('proposal.changed', { proposal_id: 'p-1', proposal_kind: 'contact' });
		await waitFor(() => expect(saved).toHaveBeenCalledOnce());
	});

	it('keeps the answer of the newest load of the proposals when an older one comes late', async () => {
		const open = proposalOf({ id: 'p-late', name: 'Muster Netz', status: 'open' });
		const rejected = { ...open, status: 'rejected' as const, note: 'Nein.', decided_by: 'u-x' };
		const later = held();
		// The load when the form opens answers at once (open); the next two wait.
		serve({ 'GET /api/v1/proposals': inTurn(() => [open], later.route) });
		const send = streamEvents();
		render(DocumentForm, props({ review: unknown }));
		const card = screen.getByRole('group', { name: m.field_contact() });
		expect(await within(card).findByText(m.proposal_state_open())).toBeTruthy();
		send('proposal.changed', { proposal_id: 'p-late', proposal_kind: 'contact' });
		send('proposal.changed', { proposal_id: 'p-late', proposal_kind: 'contact' });
		await waitFor(() => expect(later.asked).toBe(2));
		// The second load (rejected) answers first, the first (still open) after it.
		later.answer([rejected], 1);
		await within(card).findByText(m.proposal_state_rejected());
		later.answer([open]);
		await settled();
		expect(within(card).queryByText(m.proposal_state_rejected())).toBeTruthy();
		expect(within(card).queryByText(m.proposal_state_open())).toBeNull();
	});
});
