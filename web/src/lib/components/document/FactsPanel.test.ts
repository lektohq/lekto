import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { calls, fakeApi, problem, sentTo } from '#lib/testing/api.ts';
import { factsOf, foundOf, numberOf } from '#lib/testing/facts.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { contactOf, lookupOf, tagOf } from '#lib/testing/master-data.ts';
import type { Facts } from '#lib/facts.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { choose } from '#lib/testing/select.ts';
import FactsPanel from './FactsPanel.svelte';

const UTILITY = 'contact-1';
const BANK = 'contact-2';
const FIELD = 'field-1';

const lookup = lookupOf({
	contacts: [
		{ id: UTILITY, name: 'Stadtwerke Musterstadt GmbH' },
		{ id: BANK, name: 'Bank Musterstadt' }
	],
	documentTypes: [],
	tags: [],
	fields: [{ id: FIELD, name: 'Rechnungsbetrag' }],
	spaces: [],
	users: []
});

const FACTS: Facts = {
	contact_id: UTILITY,
	editable: false,
	named: [
		{
			contact_id: UTILITY,
			name: 'Stadtwerke Musterstadt GmbH',
			alias: false,
			in_text: true,
			in_code: false,
			spans: [{ start: 0, end: 22, locations: [] }]
		}
	],
	identifiers: [
		{
			kind: 'iban',
			value: 'DE89370400440532013000',
			contact_id: UTILITY,
			in_text: true,
			in_code: true,
			origins: ['pattern', 'code'],
			state: 'found',
			kept: true,
			spans: [{ start: 40, end: 67, locations: [] }],
			other_contacts: 0
		},
		{
			kind: 'customer_number',
			value: '12345678',
			contact_id: null,
			in_text: true,
			in_code: false,
			origins: ['pattern'],
			state: 'found',
			kept: true,
			spans: [{ start: 80, end: 89, locations: [] }],
			other_contacts: 0
		},
		{
			kind: 'iban',
			value: 'DE02120300000000202051',
			contact_id: null,
			in_text: true,
			in_code: false,
			origins: ['pattern'],
			state: 'found',
			kept: true,
			spans: [{ start: 100, end: 127, locations: [] }],
			other_contacts: 6
		}
	],
	codes: [
		{
			format: 'QR Code',
			text: 'BCD\n002',
			places: [{ page: 1, boxes: [{ x: 0.7, y: 0.8, width: 0.1, height: 0.1 }] }],
			giro: {
				name: 'Stadtwerke Musterstadt GmbH',
				iban: 'DE89370400440532013000',
				bic: 'MUSTDEM1XXX',
				amount: { amount: '84.20', currency: 'EUR' },
				purpose: 'Abschlag 03/2026'
			},
			identifiers: [{ kind: 'iban', value: 'DE89370400440532013000' }],
			fields: [FIELD]
		},
		{
			format: 'Data Matrix',
			text: 'DEA5E12C0001',
			// The same code on two pages: one entry.
			places: [
				{ page: 2, boxes: [{ x: 0.8, y: 0.05, width: 0.1, height: 0.05 }] },
				{ page: 4, boxes: [{ x: 0.8, y: 0.05, width: 0.1, height: 0.05 }] }
			],
			giro: null,
			identifiers: [],
			fields: []
		}
	]
};

let fetchMock: ReturnType<typeof fakeApi>;

function props(overrides: Record<string, unknown> = {}) {
	return {
		facts: FACTS,
		documentId: 'doc-1',
		lookup,
		admin: true,
		onmark: vi.fn(),
		onshowcode: vi.fn(),
		onchanged: vi.fn(),
		...overrides
	};
}

beforeEach(() => {
	signIn('admin');
	// Every change succeeds; the panel reloads through `onchanged`.
	fetchMock = fakeApi({
		[`POST /api/v1/contacts/${UTILITY}/identifiers`]: () => contactOf({ id: UTILITY }),
		[`POST /api/v1/contacts/${BANK}/identifiers`]: () => contactOf({ id: BANK }),
		'POST /api/v1/documents/doc-1/facts/decisions': () => factsOf()
	});
	vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
	session.clear();
});

/** The name of the button that pins any value as a number, in the messages' words. */
const pinAny = (name: string) => {
	const [before, after] = m.facts_attach_value({ value: '§' }).split('§');
	return name.startsWith(before) && name.endsWith(after);
};

/** The lines of the rows that back the document's contact. */
const backing = () =>
	screen.getAllByText(m.facts_backs(), { exact: false }).map((line) => line.closest('div')!);

describe('FactsPanel', () => {
	it('shows what supports the contact, what has no contact, and the codes', () => {
		render(FactsPanel, props());
		expect(screen.getByRole('heading', { name: m.facts_title() })).toBeTruthy();
		expect(backing()[0].textContent).toContain('Stadtwerke Musterstadt GmbH');
		// The IBAN as a fact, and as the GiroCode's.
		expect(screen.getAllByText('DE89 3704 0044 0532 0130 00')).toHaveLength(2);
		expect(screen.getAllByText(m.facts_unknown()).length).toBeGreaterThan(0);
		expect(screen.getByText('12345678')).toBeTruthy();
		// The owner's own IBAN stands on many contacts' documents.
		expect(screen.getByText(m.facts_other_contacts({ count: 6 }))).toBeTruthy();
		// Only a pin to attach, its label on hover.
		expect(screen.getAllByRole('button', { name: pinAny })).toHaveLength(2);
		// The GiroCode read, its amount as the field's; another code as it is.
		expect(screen.getByText(m.code_giro())).toBeTruthy();
		expect(screen.getByText(m.code_same_as({ field: 'Rechnungsbetrag' }))).toBeTruthy();
		expect(screen.getByText('DEA5E12C0001')).toBeTruthy();
	});

	it('lists every number in one card, each saying what it belongs to', () => {
		const theirs = { ...FACTS.identifiers[2], value: 'DE17100500000123456789', contact_id: BANK };
		const numbers = [
			{ kind: 'invoice_number', value: '4711', origins: ['pattern'], state: 'found', spans: [] }
		];
		render(FactsPanel, props({ facts: { ...FACTS, identifiers: [theirs], numbers } }));
		const card = screen.getByRole('region', { name: m.facts_title() });
		const line = within(card).getByText(m.facts_belongs(), { exact: false }).closest('div')!;
		expect(within(line).getByRole('button', { name: 'Bank Musterstadt' })).toBeTruthy();
		expect(within(card).getByText('4711')).toBeTruthy();
		expect(screen.getAllByRole('heading', { name: m.facts_title() })).toHaveLength(1);
	});

	it('marks a fact while hovered, and keeps it on a click', async () => {
		const onmark = vi.fn();
		render(FactsPanel, props({ onmark }));
		const customer = screen.getByRole('button', {
			name: new RegExp(`^${m.identifier_kind_customer_number()}`)
		});
		await fireEvent.mouseEnter(customer.parentElement!.parentElement!);
		const spans = [{ start: 80, end: 89, locations: [] }];
		// On the pages under its kind.
		const kind = m.identifier_kind_customer_number();
		expect(onmark).toHaveBeenLastCalledWith(spans, false, kind);
		await fireEvent.click(customer);
		expect(onmark).toHaveBeenLastCalledWith(spans, true, kind);
		expect(customer.getAttribute('aria-pressed')).toBe('true');
	});

	it('marks the row under the pointer before the one kept, which a second click lets go', async () => {
		const onmark = vi.fn();
		const kept = numberOf('invoice_number', '4711', {
			spans: [{ start: 30, end: 34, locations: [] }]
		});
		const decided = numberOf('contract_number', 'V-12345', {
			origins: ['person'],
			state: 'added',
			spans: [{ start: 50, end: 57, locations: [] }]
		});
		const facts = factsOf({ numbers: [kept], decided: [decided] });
		render(FactsPanel, props({ onmark, facts }));
		const row = (kind: () => string) =>
			screen.getByRole('button', { name: new RegExp(`^${kind()}`) });
		const marked = () => onmark.mock.lastCall;
		const number = [kept.spans, m.identifier_kind_invoice_number()];
		await fireEvent.click(row(m.identifier_kind_invoice_number));
		expect(marked()).toEqual([number[0], true, number[1]]);

		const other = row(m.identifier_kind_contract_number).closest('[role="presentation"]')!;
		await fireEvent.mouseEnter(other);
		expect(marked()).toEqual([decided.spans, false, m.identifier_kind_contract_number()]);
		await fireEvent.mouseLeave(other);
		expect(marked()).toEqual([number[0], false, number[1]]);

		await fireEvent.click(row(m.identifier_kind_invoice_number));
		expect(marked()).toEqual([[], false, '']);
	});

	it('lists the document’s numbers and marks them', async () => {
		const onmark = vi.fn();
		const spans = [{ start: 30, end: 34, locations: [] }];
		const numbers = [
			{
				kind: 'invoice_number',
				value: '4711',
				written: '4711',
				origins: ['pattern'],
				state: 'found',
				spans
			}
		];
		render(FactsPanel, props({ onmark, facts: { ...FACTS, numbers } }));
		expect(screen.getByRole('heading', { name: m.facts_title() })).toBeTruthy();
		const row = screen.getByRole('button', {
			name: new RegExp(`^${m.identifier_kind_invoice_number()}`)
		});
		expect(row.textContent).toContain('4711');
		await fireEvent.mouseEnter(row.closest('[role="presentation"]')!);
		expect(onmark).toHaveBeenLastCalledWith(spans, false, m.identifier_kind_invoice_number());
	});

	// A long statement brings hundreds of facts.
	it('shows the first 20 of a long group, the rest on request, anew for the next document', async () => {
		const pad = (n: number) => String(n).padStart(3, '0');
		const facts: Facts = {
			...FACTS,
			named: [],
			codes: [],
			identifiers: Array.from({ length: 45 }, (_, n) => ({
				kind: 'iban',
				value: `DE00123450000000000${pad(n)}`,
				contact_id: null,
				in_text: true,
				in_code: false,
				origins: ['pattern'],
				state: 'found',
				kept: true,
				spans: [],
				other_contacts: 0
			})),
			numbers: Array.from({ length: 25 }, (_, n) => ({
				kind: 'customer_number',
				value: `12345-${pad(n)}`,
				written: `12345-${pad(n)}`,
				origins: ['pattern'],
				state: 'found',
				spans: []
			}))
		};
		const rows = (kind: () => string) =>
			screen.queryAllByRole('button', { name: new RegExp(`^${kind()}`) }).length;
		const { rerender } = render(FactsPanel, props({ facts }));
		expect([rows(m.identifier_kind_iban), rows(m.identifier_kind_customer_number)]).toEqual([
			20, 20
		]);

		await userEvent.click(screen.getByRole('button', { name: m.facts_more({ count: '25' }) }));
		expect([rows(m.identifier_kind_iban), rows(m.identifier_kind_customer_number)]).toEqual([
			45, 20
		]);
		await userEvent.click(screen.getByRole('button', { name: m.facts_fewer() }));
		expect(rows(m.identifier_kind_iban)).toBe(20);

		await userEvent.click(screen.getByRole('button', { name: m.facts_more({ count: '5' }) }));
		expect(rows(m.identifier_kind_customer_number)).toBe(25);
		await rerender(props({ facts, documentId: 'doc-2' }));
		expect(rows(m.identifier_kind_customer_number)).toBe(20);
	});

	it('marks what of a code stands in the text, and shows a code on each of its pages', async () => {
		const onmark = vi.fn();
		const onshowcode = vi.fn();
		render(FactsPanel, props({ onmark, onshowcode }));
		await fireEvent.click(
			screen.getByRole('button', { name: m.codes_mark({ format: 'QR Code' }) })
		);
		expect(onmark).toHaveBeenLastCalledWith(
			[{ start: 40, end: 67, locations: [] }],
			true,
			'QR Code'
		);
		await fireEvent.click(screen.getByRole('button', { name: m.source_jump({ page: 1 }) }));
		expect(onshowcode).toHaveBeenLastCalledWith(FACTS.codes![0], FACTS.codes![0].places[0]);
		const matrix = FACTS.codes![1];
		expect(screen.getAllByRole('button', { name: m.source_jump({ page: 2 }) })).toHaveLength(1);
		await fireEvent.click(screen.getByRole('button', { name: m.source_jump({ page: 4 }) }));
		expect(onshowcode).toHaveBeenLastCalledWith(matrix, matrix.places[1]);
	});

	it('lets an admin attach an identifier to the document contact', async () => {
		const onchanged = vi.fn();
		render(FactsPanel, props({ onchanged }));
		const user = userEvent.setup();
		await user.click(screen.getAllByRole('button', { name: pinAny })[0]);
		const form = screen.getByText(
			m.facts_attach_title({ kind: m.identifier_kind_customer_number() })
		).parentElement!;
		expect(
			within(form)
				.getByRole('radio', { name: /Stadtwerke Musterstadt GmbH/ })
				.getAttribute('value')
		).toBe('document');
		await user.click(within(form).getByRole('button', { name: m.facts_attach() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalled());
		// The document it is attached from is spared from judging again: its reviewer decides it.
		expect(await sentTo(fetchMock, `POST /api/v1/contacts/${UTILITY}/identifiers`)).toEqual({
			kind: 'customer_number',
			value: '12345678',
			from_document_id: 'doc-1'
		});
	});

	it('shows one form at a time, to attach an identifier or to decide about a fact', async () => {
		const number = {
			kind: 'invoice_number' as const,
			value: '4711',
			written: '4711',
			origins: ['pattern' as const],
			state: 'found' as const,
			spans: []
		};
		render(FactsPanel, props({ facts: { ...FACTS, editable: true, numbers: [number] } }));
		const user = userEvent.setup();
		const decide = screen.getByRole('button', {
			name: m.facts_decide_value_label({ value: '4711' })
		});
		const value = () => screen.queryByRole('textbox', { name: m.facts_decide_value() });
		const targets = () =>
			screen.queryByRole('radiogroup', {
				name: m.facts_attach_title({ kind: m.identifier_kind_customer_number() })
			});

		await user.click(decide);
		expect([value() !== null, targets() !== null]).toEqual([true, false]);
		await user.click(screen.getAllByRole('button', { name: pinAny })[0]);
		expect([value() !== null, targets() !== null]).toEqual([false, true]);
		await user.click(decide);
		expect([value() !== null, targets() !== null]).toEqual([true, false]);
	});

	it('attaches an identifier to another contact, found by searching', async () => {
		render(FactsPanel, props());
		const user = userEvent.setup();
		await user.click(screen.getAllByRole('button', { name: pinAny })[0]);
		// Where it goes are cards; the other contact is searched for.
		const targets = screen.getByRole('radiogroup', {
			name: m.facts_attach_title({ kind: m.identifier_kind_customer_number() })
		});
		expect(within(targets).getAllByRole('radio')).toHaveLength(2);
		await user.click(within(targets).getByRole('radio', { name: m.facts_attach_other() }));
		await choose(user, screen.getByLabelText(m.facts_attach_other(), { selector: 'button' }), BANK);
		await user.click(screen.getByRole('button', { name: m.facts_attach() }));
		expect(calls(fetchMock)[0]).toBe(`POST /api/v1/contacts/${BANK}/identifiers`);
	});

	it("attaches an identifier with a topic of the contact, the document's at first", async () => {
		const topic = (id: string, name: string) => tagOf({ id, name, scope: 'topic' });
		const withTopics = lookupOf({
			...lookup,
			contacts: [{ ...lookup.contacts[0], topic_ids: ['p1', 'p2'] }, lookup.contacts[1]],
			tags: [topic('p1', 'Arbeit'), topic('p2', 'Kranken'), topic('p3', 'Recht')]
		});
		render(FactsPanel, props({ lookup: withTopics, topicId: 'p1' }));
		const user = userEvent.setup();
		await user.click(screen.getAllByRole('button', { name: pinAny })[0]);
		// The topic is the tag picker with one choice: the document's is chosen.
		const field = screen.getByRole('group', { name: m.facts_attach_topic() });
		await user.click(
			within(field).getByRole('button', { name: m.picker_change({ name: 'Arbeit' }) })
		);
		const radios = () => [...document.querySelectorAll<HTMLInputElement>('input[type="radio"]')];
		const offered = () =>
			radios()
				.filter((radio) => radio.name !== 'attach-target')
				.map((radio) => radio.ariaLabel);
		await waitFor(() => expect(offered()).toEqual(['Arbeit', 'Kranken']));
		await user.click(radios().find((radio) => radio.ariaLabel === 'Kranken')!);
		await waitFor(() => expect(offered()).toEqual([]));
		await user.click(screen.getByRole('button', { name: m.facts_attach() }));
		expect(await sentTo(fetchMock, `POST /api/v1/contacts/${UTILITY}/identifiers`)).toEqual({
			kind: 'customer_number',
			value: '12345678',
			topic_id: 'p2',
			from_document_id: 'doc-1'
		});
	});

	it('waits for the other contact, and points to the document’s topic where that one has it', async () => {
		const topic = (id: string, name: string) => tagOf({ id, name, scope: 'topic' });
		const withTopics = lookupOf({
			...lookup,
			contacts: [
				{ ...lookup.contacts[0], topic_ids: ['p2'] },
				{ ...lookup.contacts[1], topic_ids: ['p1', 'p3'] }
			],
			tags: [topic('p1', 'Arbeit'), topic('p2', 'Kranken'), topic('p3', 'Recht')]
		});
		render(FactsPanel, props({ lookup: withTopics, topicId: 'p1' }));
		const user = userEvent.setup();
		await user.click(screen.getAllByRole('button', { name: pinAny })[0]);
		const taken = (name: string) =>
			screen.queryByRole('button', { name: m.picker_change({ name }) }) !== null;
		const attach = () => screen.getByRole('button', { name: m.facts_attach() });
		// The document's contact does not have the document's topic.
		expect(taken('Arbeit')).toBe(false);
		expect(isOff(attach())).toBe(false);

		await user.click(screen.getByRole('radio', { name: m.facts_attach_other() }));
		expect(isOff(attach())).toBe(true);
		await choose(user, screen.getByLabelText(m.facts_attach_other(), { selector: 'button' }), BANK);
		expect(isOff(attach())).toBe(false);
		expect(taken('Arbeit')).toBe(true);
		await user.click(attach());
		expect(await sentTo(fetchMock, `POST /api/v1/contacts/${BANK}/identifiers`)).toEqual({
			kind: 'customer_number',
			value: '12345678',
			topic_id: 'p1',
			from_document_id: 'doc-1'
		});
	});

	it('takes a fact as it was found for no decision to undo', async () => {
		const found = numberOf('invoice_number', '4711');
		const corrected = numberOf('contract_number', 'V-12345', { state: 'corrected' });
		const facts = factsOf({ editable: true, numbers: [found, corrected] });
		render(FactsPanel, props({ facts }));
		const undoAt = async (value: string) => {
			await userEvent.click(
				screen.getByRole('button', { name: m.facts_decide_value_label({ value }) })
			);
			return screen.queryAllByRole('button', { name: m.facts_decide_undo() }).length;
		};
		expect(await undoAt('4711')).toBe(0);
		expect(await undoAt('V-12345')).toBe(1);
	});

	it('lets an editor correct, reject and add a fact (#145)', async () => {
		const onchanged = vi.fn();
		const number = {
			kind: 'invoice_number' as const,
			value: '4711',
			written: '4711',
			origins: ['pattern' as const],
			state: 'found' as const,
			spans: []
		};
		const rejected = { ...number, value: 'M77', written: 'M-77', state: 'rejected' as const };
		render(
			FactsPanel,
			props({ onchanged, facts: { ...FACTS, editable: true, numbers: [number, rejected] } })
		);
		const user = userEvent.setup();
		const sent = () => sentTo(fetchMock, 'POST /api/v1/documents/doc-1/facts/decisions');

		// Its value corrected.
		await user.click(
			screen.getByRole('button', { name: m.facts_decide_value_label({ value: '4711' }) })
		);
		const value = screen.getByRole('textbox', { name: m.facts_decide_value() });
		await user.clear(value);
		await user.type(value, '4712');
		await user.click(screen.getByRole('button', { name: m.facts_decide_save() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalledTimes(1));
		expect(await sent()).toEqual({
			at_contact: false,
			action: 'correct',
			kind: 'invoice_number',
			value: '4711',
			new_value: '4712'
		});

		// A rejected one is only restored.
		expect(screen.getByText(m.facts_state_rejected())).toBeTruthy();
		await user.click(
			screen.getByRole('button', { name: m.facts_decide_value_label({ value: 'M-77' }) })
		);
		expect(screen.queryByRole('button', { name: m.facts_decide_save() })).toBeNull();
		await user.click(screen.getByRole('button', { name: m.facts_decide_restore() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalledTimes(2));
		expect((await sent()).action).toBe('withdraw');

		// Added.
		await user.click(screen.getByRole('button', { name: m.facts_add() }));
		await user.type(screen.getByRole('textbox', { name: m.facts_decide_value() }), 'R-1001');
		await user.click(screen.getByRole('button', { name: m.facts_add_save() }));
		await waitFor(() => expect(onchanged).toHaveBeenCalledTimes(3));
		expect(await sent()).toEqual({
			at_contact: false,
			action: 'add',
			kind: 'invoice_number',
			value: 'R-1001'
		});
	});

	it('keeps what was typed and chosen, with the reason, when a decision or attaching fails', async () => {
		const failure = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const refused = () => problem(409, { detail: 'Decided meanwhile.' });
		vi.stubGlobal(
			'fetch',
			fakeApi({
				[`POST /api/v1/contacts/${UTILITY}/identifiers`]: refused,
				'POST /api/v1/documents/doc-1/facts/decisions': refused
			})
		);
		const onchanged = vi.fn();
		const facts = { ...FACTS, editable: true };
		render(FactsPanel, props({ facts, onchanged }));
		const user = userEvent.setup();
		await user.click(
			screen.getByRole('button', { name: m.facts_decide_value_label({ value: '12345678' }) })
		);
		const value = screen.getByRole('textbox', { name: m.facts_decide_value() });
		await user.type(value, '9');
		await user.click(screen.getByRole('button', { name: m.facts_decide_save() }));
		await waitFor(() => expect(failure).toHaveBeenCalledExactlyOnceWith('Decided meanwhile.'));
		expect(value).toHaveProperty('value', '123456789');

		await user.click(screen.getAllByRole('button', { name: pinAny })[0]);
		await user.click(screen.getByRole('button', { name: m.facts_attach() }));
		await waitFor(() => expect(failure).toHaveBeenCalledTimes(2));
		expect(failure).toHaveBeenLastCalledWith('Decided meanwhile.');
		expect(screen.getByRole('radiogroup')).toBeTruthy();
		expect(onchanged).not.toHaveBeenCalled();
	});

	it('closes the form to attach where a decision is opened', async () => {
		render(FactsPanel, props({ facts: { ...FACTS, editable: true } }));
		await userEvent.click(screen.getAllByRole('button', { name: pinAny })[0]);
		expect(screen.getByRole('radiogroup')).toBeTruthy();
		await userEvent.click(
			screen.getByRole('button', { name: m.facts_decide_value_label({ value: '12345678' }) })
		);
		expect(screen.queryByRole('radiogroup')).toBeNull();
	});

	it('offers to correct a value at the contact too only to who maintains the contacts', async () => {
		const offered = async (...roles: ('manage:contacts' | 'manage:contacts_create')[]) => {
			signIn('user', { roles });
			const view = render(FactsPanel, props({ admin: false, facts: { ...FACTS, editable: true } }));
			await userEvent.click(
				screen.getByRole('button', { name: m.facts_decide_value_label({ value: '12345678' }) })
			);
			await userEvent.type(screen.getByRole('textbox', { name: m.facts_decide_value() }), '9');
			const choices = screen.queryAllByRole('checkbox', {
				name: m.facts_decide_at_contact({ contact: 'Stadtwerke Musterstadt GmbH' })
			});
			view.unmount();
			return choices.length;
		};
		expect(await offered('manage:contacts')).toBe(1);
		expect(await offered('manage:contacts_create')).toBe(0);
	});

	it('offers no decision about an identifier Lekto did not keep, and no pin for a rejected one', () => {
		const kept = foundOf('customer_number', '1111');
		const unkept = foundOf('customer_number', '2222', { kept: false });
		const rejected = foundOf('customer_number', '3333', { state: 'rejected' });
		const facts = factsOf({ editable: true, identifiers: [kept, unkept, rejected] });
		render(FactsPanel, props({ facts }));
		const named = (name: (value: string) => string) =>
			facts.identifiers
				.map(({ value }) => value)
				.filter((value) => screen.queryByRole('button', { name: name(value) }));
		expect(named((value) => m.facts_decide_value_label({ value }))).toEqual(['1111', '3333']);
		expect(named((value) => m.facts_attach_value({ value }))).toEqual(['1111', '2222']);
	});

	it('lets nobody correct or add a fact who may not edit the document', () => {
		const asked = (editable: boolean) => {
			const facts = { ...FACTS, numbers: [numberOf('invoice_number', '4711')], editable };
			const view = render(FactsPanel, props({ facts }));
			const decides = screen.queryAllByRole('button', {
				name: new RegExp(m.facts_decide_value_label({ value: '.*' }))
			});
			const adds = screen.queryAllByRole('button', { name: m.facts_add() });
			view.unmount();
			return [decides.length, adds.length];
		};
		expect(asked(true)).toEqual([4, 1]); // the number and the three identifiers
		expect(asked(false)).toEqual([0, 0]);
	});

	it("opens the contact's dialog from its name, for admins", async () => {
		const open = vi.spyOn(masterDataDialogs, 'open').mockImplementation(() => {});
		render(FactsPanel, props());
		await fireEvent.click(
			within(backing()[0]).getByRole('button', { name: 'Stadtwerke Musterstadt GmbH' })
		);
		expect(open).toHaveBeenCalledWith('contacts', UTILITY);
		open.mockRestore();
	});

	it('names the other contacts an identifier stands with, each to open, and the code’s', async () => {
		const open = vi.spyOn(masterDataDialogs, 'open').mockImplementation(() => {});
		const facts = {
			...FACTS,
			identifiers: FACTS.identifiers.map((item) =>
				item.other_contacts ? { ...item, other_contacts: 1, other_contact_ids: [BANK] } : item
			)
		};
		render(FactsPanel, props({ facts }));
		const warning = screen.getByText(m.facts_other_contacts_of()).closest('div')!;
		await fireEvent.click(within(warning).getByRole('button', { name: 'Bank Musterstadt' }));
		expect(open).toHaveBeenLastCalledWith('contacts', BANK);
		// The GiroCode's IBAN is the utility's: the code names it.
		const giro = screen.getByText(m.code_giro()).closest('div')!.parentElement!;
		expect(within(giro).getByRole('button', { name: 'Stadtwerke Musterstadt GmbH' })).toBeTruthy();
		open.mockRestore();
	});

	it('knows the contact of a code’s IBAN however the code writes it', () => {
		const [code] = FACTS.codes!;
		const giro = { ...code.giro!, iban: 'de89 3704 0044 0532 0130 00' };
		render(FactsPanel, props({ facts: { ...FACTS, codes: [{ ...code, giro }] } }));
		const read = screen.getByText(m.code_giro()).closest('div')!.parentElement!;
		expect(within(read).getByRole('button', { name: 'Stadtwerke Musterstadt GmbH' })).toBeTruthy();
	});

	it('offers attaching to who maintains the contacts by a role', () => {
		signIn('user', { roles: ['manage:contacts'] });
		render(FactsPanel, props({ admin: false }));
		expect(screen.getAllByRole('button', { name: pinAny }).length).toBeGreaterThan(0);
		expect(screen.queryByText(m.facts_attach_admins())).toBeNull();
	});

	it('offers nothing to attach to those who do not maintain the contacts', () => {
		signIn('user', { roles: ['manage:contacts_create'] });
		render(FactsPanel, props({ admin: false }));
		expect(within(backing()[0]).queryByRole('button')).toBeNull();
		expect(screen.queryAllByRole('button', { name: pinAny })).toHaveLength(0);
		expect(screen.getByText(m.facts_attach_admins())).toBeTruthy();
	});

	it('folds the numbers of third parties away, with their holders', async () => {
		const payee = {
			...FACTS.identifiers[2],
			value: 'DE17100500000123456789',
			contact_id: BANK,
			holder: { kind: 'third_party', name: 'Muster Hausverwaltung', source: 'rule' }
		} as Facts['identifiers'][number];
		render(FactsPanel, props({ facts: { ...FACTS, identifiers: [...FACTS.identifiers, payee] } }));
		const fold = screen.getByRole('button', { name: new RegExp(m.facts_third_one()) });
		expect(fold.getAttribute('aria-expanded')).toBe('false');
		expect(screen.queryByText('DE17 1005 0000 0123 4567 89')).toBeNull();
		await userEvent.click(fold);
		expect(fold.getAttribute('aria-expanded')).toBe('true');
		expect(screen.getByText('DE17 1005 0000 0123 4567 89')).toBeTruthy();
		expect(
			screen.getByText(
				m.facts_holder_named({
					holder: m.fact_holder_third_party(),
					name: 'Muster Hausverwaltung',
					source: m.fact_holder_source_rule()
				})
			)
		).toBeTruthy();
	});

	it('names the contact an identifier is rejected at, with nothing to attach', () => {
		const rejected = {
			...FACTS.identifiers[2],
			rejected_at: BANK,
			holder: { kind: 'recipient', name: null, source: 'rule' }
		} as Facts['identifiers'][number];
		render(
			FactsPanel,
			props({ facts: { ...FACTS, identifiers: [FACTS.identifiers[0], rejected] } })
		);
		expect(screen.getByText(m.facts_rejected_at({ contact: 'Bank Musterstadt' }))).toBeTruthy();
		expect(
			screen.queryByRole('button', {
				name: m.facts_attach_value({ value: 'DE02 1203 0000 0000 2020 51' })
			})
		).toBeNull();
	});

	it('says when the codes are not read yet', () => {
		render(FactsPanel, props({ facts: { ...FACTS, codes: null } }));
		expect(screen.getByText(m.codes_unread())).toBeTruthy();
	});
});
