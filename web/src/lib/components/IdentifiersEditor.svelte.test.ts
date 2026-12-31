import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	identifierKinds,
	type IdentifierKind,
	type IdentifierRow,
	kindLabel,
	row
} from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { calls, fakeApi } from '#lib/testing/api.ts';
import { tagOf, userOf } from '#lib/testing/master-data.ts';
import { goTo, testPage } from '#lib/testing/page-state.svelte.ts';
import { choose, optionsOf, selectedValue } from '#lib/testing/select.ts';
import IdentifiersEditor from './IdentifiersEditor.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

const WORK = tagOf({ id: 'p1', name: 'Arbeit', scope: 'topic', color: 'violet' });

afterEach(() => phone.override(null));

/** The editor with IBANs among its kinds, as a profile's offers them: the lines of an IBAN
 * show how a value is printed. */
const KINDS: readonly IdentifierKind[] = ['iban', ...identifierKinds()];

function editor(rows: IdentifierRow[], extra: Record<string, unknown> = {}) {
	const props = $state({
		rows,
		topics: [WORK],
		opened: null as number | null,
		kinds: KINDS,
		...extra
	});
	render(IdentifiersEditor, props);
	return props;
}

const line = (value: string | RegExp) => screen.getByRole('button', { name: value });

describe('IdentifiersEditor', () => {
	it('groups the identifiers by kind, one line each, and opens one at a time', async () => {
		const user = userEvent.setup();
		const props = editor([
			row('personnel_number', '4711', 'manual', 'p1'),
			row('iban', 'DE89370400440532013000', 'learned'),
			row('customer_number', 'KD-1', 'rejected')
		]);
		expect(
			screen.getByRole('heading', { name: `${kindLabel('personnel_number')} 1` })
		).toBeTruthy();
		expect(screen.getByRole('heading', { name: `${kindLabel('iban')} 1` })).toBeTruthy();
		const personnel = line(/^4711/);
		expect(within(personnel).getByText('Arbeit')).toBeTruthy();
		// An IBAN as it is printed, in groups of four.
		expect(
			within(line(/^DE89 3704 0044 0532 0130 00/)).getByText(m.identifier_learned())
		).toBeTruthy();
		expect(within(line(/^KD-1/)).getByText(m.identifier_rejected())).toBeTruthy();
		// Closed, the lines have no fields.
		expect(personnel.getAttribute('aria-expanded')).toBe('false');
		expect(screen.queryByLabelText(m.identifier_value())).toBeNull();
		await user.click(personnel);
		expect(personnel.getAttribute('aria-expanded')).toBe('true');
		const value = screen.getByLabelText(m.identifier_value()) as HTMLInputElement;
		expect(value.value).toBe('4711');
		await user.clear(value);
		await user.type(value, '0815{Enter}');
		// Enter closes the line; the change stays.
		expect(screen.queryByLabelText(m.identifier_value())).toBeNull();
		expect(props.rows[0].value).toBe('0815');
		// A learned one is taken over, a rejected one allowed again.
		await user.click(line(/^DE89/));
		expect(screen.getByText(m.identifier_learned_note())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.identifier_keep() }));
		expect(props.rows[1].source).toBe('manual');
		await user.click(line(/^KD-1/));
		expect(line(/^DE89/).getAttribute('aria-expanded')).toBe('false');
		await user.click(screen.getByRole('button', { name: m.identifier_unblock() }));
		expect(props.rows.map((item) => item.value)).toEqual(['0815', 'DE89370400440532013000']);
	});

	it('keeps Enter in a value from the form it stands in, and leaves other keys', async () => {
		const open = row('customer_number', 'KD-1');
		editor([open], { opened: open.key });
		const value = screen.getByLabelText(m.identifier_value());
		expect(await fireEvent.keyDown(value, { key: 'a' })).toBe(true);
		expect(await fireEvent.keyDown(value, { key: 'Enter' })).toBe(false);
	});

	it('offers for whose number it is nobody, and also the inactive user it already names', async () => {
		const user = userEvent.setup();
		const users = [
			userOf({ id: 'u2', username: 'jane', active: false }),
			userOf({ id: 'u3', username: 'john', active: false })
		];
		editor([row('customer_number', 'KD-1', 'manual', null, 'u2')], { users });
		await user.click(line(/^KD-1/));
		const offered = await optionsOf(screen.getByLabelText(m.identifier_user()));
		expect(offered.map((option) => option.value)).toEqual(['', 'u2']);
	});

	it('adds one opened, ready to type, and removes it', async () => {
		const user = userEvent.setup();
		const props = editor([row('iban', 'DE89370400440532013000')]);
		await user.click(screen.getByRole('button', { name: m.identifier_add_short() }));
		expect(props.rows).toHaveLength(2);
		expect(document.activeElement).toBe(screen.getByLabelText(m.identifier_value()));
		expect(line(m.identifier_new()).getAttribute('aria-expanded')).toBe('true');
		await user.click(
			screen.getByRole('button', { name: m.identifier_remove_named({ value: m.identifier_new() }) })
		);
		expect(props.rows).toHaveLength(1);
	});

	it('finds identifiers by value written with spaces, by kind and by topic', async () => {
		const user = userEvent.setup();
		editor([
			row('personnel_number', '4711', 'manual', 'p1'),
			row('iban', 'DE89370400440532013000')
		]);
		const search = screen.getByLabelText(m.identifier_search());
		await user.type(search, 'arbeit');
		expect(screen.queryByRole('button', { name: /^DE89/ })).toBeNull();
		expect(line(/^4711/)).toBeTruthy();
		await user.clear(search);
		await user.type(search, 'DE89 3704');
		expect(screen.queryByRole('button', { name: /^4711/ })).toBeNull();
		await user.clear(search);
		await user.type(search, 'nichts');
		expect(screen.getByText(m.assignment_none_found())).toBeTruthy();
	});

	// Words of one line from any of its columns, in any order, as every search of the browser.
	it.each([
		[`${kindLabel('iban')} de89`],
		[`de89 ${kindLabel('iban')}`],
		['arbeit de89'],
		['de89 arbeit'],
		['muster arbeit'],
		['3704 muster'],
		['DE89 3704 0044'],
		['de893704']
	])('finds a line by "%s"', async (words) => {
		const user = userEvent.setup();
		editor(
			[
				row('iban', 'DE89370400440532013000', 'manual', 'p1', null, 'c1'),
				row('personnel_number', '4711', 'manual', null, null, 'c2')
			],
			{
				contacts: [
					{ id: 'c1', name: 'Muster Versicherung', topic_ids: ['p1'] },
					{ id: 'c2', name: 'Stadtwerke', topic_ids: [] }
				]
			}
		);
		await user.type(screen.getByLabelText(m.identifier_search()), words);
		expect(screen.getByRole('button', { name: /^Muster Versicherung/ })).toBeTruthy();
		expect(screen.queryByRole('button', { name: /^Stadtwerke/ })).toBeNull();
	});

	it('finds a value written with spaces by its digits run together', async () => {
		const user = userEvent.setup();
		editor([row('iban', 'DE89 3704 0044'), row('personnel_number', '4711')]);
		await user.type(screen.getByLabelText(m.identifier_search()), 'de893704');
		expect(line(/^DE89/)).toBeTruthy();
		expect(screen.queryByRole('button', { name: /^4711/ })).toBeNull();
	});

	it('shows what the API refused in the open line', () => {
		const refused = row('iban', 'DE00 1234');
		editor([refused], {
			opened: refused.key,
			errors: { [refused.key]: "'DE00 1234' is not a valid IBAN" }
		});
		expect(screen.getByRole('alert').textContent).toContain('is not a valid IBAN');
		const field = screen.getByLabelText(m.identifier_value());
		expect(field.getAttribute('aria-invalid')).toBe('true');
		// The error belongs to the field: who lands on it hears why.
		expect(
			globalThis.document.getElementById(field.getAttribute('aria-describedby') ?? '')?.textContent
		).toContain('is not a valid IBAN');
	});

	it('says what the API refused in a closed line too, not by colour alone', () => {
		const refused = row('iban', 'DE00 1234');
		editor([refused], { errors: { [refused.key]: "'DE00 1234' is not a valid IBAN" } });
		expect(
			screen.getByText("'DE00 1234' is not a valid IBAN", { selector: '.sr-only' })
		).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('says so when there is none, and adds with a round button on a phone', async () => {
		phone.override(true);
		const user = userEvent.setup();
		const props = editor([]);
		expect(screen.getByText(m.identifier_none())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.identifier_add() }));
		expect(props.rows).toHaveLength(1);
	});
});

describe('IdentifiersEditor, a user’s identifiers at contacts', () => {
	const contacts = [
		{ id: 'insurer', name: 'Muster Versicherung', topic_ids: [] },
		{ id: 'utility', name: 'Stadtwerke', topic_ids: [] }
	];
	const numbers = () => [
		row('customer_number', 'K1', 'manual', null, null, 'utility'),
		row('meter_number', 'Z2', 'learned', null, null, 'utility'),
		row('contract_number', 'P3', 'learned', null, null, 'insurer'),
		row('customer_number', 'K4', 'rejected', null, null, 'insurer')
	];
	const group = (name: string) => screen.getByRole('button', { name: new RegExp(`^${name}`) });

	it('groups them by contact, closed, with the kinds each holds', async () => {
		const user = userEvent.setup();
		editor(numbers(), { contacts, kinds: ['customer_number', 'contract_number', 'meter_number'] });
		const insurer = group('Muster Versicherung');
		const utility = group('Stadtwerke');
		// By name; each names its kinds in their order and how many there are.
		expect(
			insurer.compareDocumentPosition(utility) & Node.DOCUMENT_POSITION_FOLLOWING
		).toBeTruthy();
		expect(utility.textContent).toContain(
			`${kindLabel('customer_number')}, ${kindLabel('meter_number')}`
		);
		expect(within(utility).getByText(m.master_identifiers_many({ count: 2 }))).toBeTruthy();
		expect(utility.getAttribute('aria-expanded')).toBe('false');
		expect(screen.queryByRole('button', { name: /K1/ })).toBeNull();
		await user.click(utility);
		expect(utility.getAttribute('aria-expanded')).toBe('true');
		// A line names its kind, not its contact.
		expect(
			within(line(new RegExp(`^${kindLabel('customer_number')}\\s*K1`))).getByText(
				kindLabel('customer_number')
			)
		).toBeTruthy();
		await user.click(utility);
		expect(screen.queryByRole('button', { name: /K1/ })).toBeNull();
	});

	it('opens every contact a search finds something at', async () => {
		const user = userEvent.setup();
		editor(numbers(), { contacts, kinds: ['customer_number', 'contract_number', 'meter_number'] });
		await user.type(screen.getByLabelText(m.identifier_search()), 'P3');
		expect(group('Muster Versicherung').getAttribute('aria-expanded')).toBe('true');
		expect(line(/P3/)).toBeTruthy();
		expect(screen.queryByRole('button', { name: /^Stadtwerke/ })).toBeNull();
		// Closed by hand during the search, it stays closed; a new search opens it.
		await user.click(group('Muster Versicherung'));
		expect(group('Muster Versicherung').getAttribute('aria-expanded')).toBe('false');
		expect(screen.queryByRole('button', { name: /P3/ })).toBeNull();
		await user.clear(screen.getByLabelText(m.identifier_search()));
		await user.type(screen.getByLabelText(m.identifier_search()), 'P3');
		expect(group('Muster Versicherung').getAttribute('aria-expanded')).toBe('true');
	});

	it('shows them by source, with how many each has', async () => {
		const user = userEvent.setup();
		editor(numbers(), { contacts, kinds: ['customer_number', 'contract_number', 'meter_number'] });
		const sources = screen.getByRole('group', { name: m.numbers_source() });
		const learned = within(sources).getByRole('button', { name: new RegExp(m.numbers_learned()) });
		expect(learned.textContent).toContain('2');
		await user.click(learned);
		await user.click(group('Muster Versicherung'));
		expect(line(/P3/)).toBeTruthy();
		expect(screen.queryByRole('button', { name: /K4/ })).toBeNull();
	});

	it('adds a new one without a contact, opened', async () => {
		const user = userEvent.setup();
		const props = editor(numbers(), { contacts, kinds: ['customer_number'] });
		await user.click(screen.getByRole('button', { name: m.identifier_add_short() }));
		expect(props.rows).toHaveLength(5);
		expect(group(m.number_contact_none()).getAttribute('aria-expanded')).toBe('true');
		// Its contact is one of many: found by searching (web/DESIGN.md, "Fields").
		const contact = screen.getByLabelText(m.number_contact());
		expect(contact.textContent).toContain(m.number_contact_choose());
		await choose(user, contact, 'utility');
		expect(props.rows[4].contact_id).toBe('utility');
		expect(selectedValue(screen.getByLabelText(m.number_contact()))).toBe('utility');
	});

	it('shows a new one while a search and a source would hide it', async () => {
		const user = userEvent.setup();
		editor(numbers(), { contacts, kinds: ['customer_number', 'contract_number', 'meter_number'] });
		const search = screen.getByLabelText(m.identifier_search()) as HTMLInputElement;
		const sources = screen.getByRole('group', { name: m.numbers_source() });
		const source = (name: string) =>
			within(sources).getByRole('button', { name: new RegExp(`^${name}`) });
		await user.type(search, 'P3');
		await user.click(source(m.numbers_learned()));
		await user.click(screen.getByRole('button', { name: m.identifier_add_short() }));
		expect(search.value).toBe('');
		expect(source(m.numbers_all()).getAttribute('aria-pressed')).toBe('true');
		expect(document.activeElement).toBe(screen.getByLabelText(m.identifier_value()));
	});

	it('opens a group closed during a search again for other words', async () => {
		const user = userEvent.setup();
		editor(numbers(), { contacts, kinds: ['customer_number', 'contract_number', 'meter_number'] });
		const search = screen.getByLabelText(m.identifier_search());
		await user.type(search, 'P');
		await user.click(group('Muster Versicherung'));
		expect(group('Muster Versicherung').getAttribute('aria-expanded')).toBe('false');
		await user.type(search, '3');
		expect(group('Muster Versicherung').getAttribute('aria-expanded')).toBe('true');
	});

	it('leaves a number that was declined learned again with "Undo"', async () => {
		const user = userEvent.setup();
		const props = editor(numbers(), { contacts, kinds: ['customer_number', 'contract_number'] });
		await user.click(group('Muster Versicherung'));
		await user.click(line(new RegExp(`^${kindLabel('customer_number')}\\s*K4`)));
		await user.click(screen.getByRole('button', { name: m.number_undo() }));
		expect(props.rows[3].source).toBe('learned');
	});

	it('offers a number only the topics its contact enables', async () => {
		const user = userEvent.setup();
		const home = tagOf({ id: 'p2', name: 'Haus', scope: 'topic' });
		editor([row('customer_number', 'K1', 'manual', null, null, 'c1')], {
			topics: [WORK, home],
			contacts: [{ id: 'c1', name: 'Muster Versicherung', topic_ids: ['p2'] }],
			kinds: ['customer_number']
		});
		await user.click(group('Muster Versicherung'));
		await user.click(line(new RegExp(`^${kindLabel('customer_number')}\\s*K1`)));
		await user.click(screen.getByRole('button', { name: m.picker_add_topic_label() }));
		const popover = await screen.findByRole('dialog', { hidden: true });
		expect(within(popover).getByLabelText('Haus')).toBeTruthy();
		expect(within(popover).queryByLabelText('Arbeit')).toBeNull();
	});
});

describe('IdentifiersEditor, where a learned one stands', () => {
	afterEach(() => {
		goTo('/ui/inbox');
	});

	it('opens the documents that show it in the Beam, or says there are none', async () => {
		const placeOf = (document_id: string) => ({
			document_id,
			title: 'Stadtwerke – Abschlag',
			date: '2026-10-01',
			excerpt: null,
			occurrences: []
		});
		let places = [placeOf('d1'), placeOf('d2')];
		const api = fakeApi({
			'POST /api/v1/identifiers/refs': async (request) => ({
				...(await request.json()),
				ref: 'REU4OQ'
			}),
			'GET /api/v1/identifiers/places/iban/REU4OQ': () => ({ places })
		});
		vi.stubGlobal('fetch', api);
		const info = vi.spyOn(toast, 'info');
		goTo('/ui/admin/master-data');
		const user = userEvent.setup();
		editor([row('iban', 'DE89370400440532013000', 'learned')]);
		await user.click(line(/^DE89/));
		await user.click(screen.getByRole('button', { name: m.identifier_whence() }));
		await waitFor(() =>
			expect(testPage.state.beam).toMatchObject({
				ids: ['d1', 'd2'],
				index: 0,
				source: { kind: 'places', identifier: 'iban', ref: 'REU4OQ' }
			})
		);
		// The value went in a body, never into an address.
		expect(calls(api).some((call) => call.includes('DE89'))).toBe(false);
		places = [];
		goTo('/ui/admin/master-data');
		await user.click(screen.getByRole('button', { name: m.identifier_whence() }));
		await waitFor(() => expect(info).toHaveBeenCalledWith(m.identifier_whence_none()));
		expect(testPage.state.beam).toBeUndefined();
	});
});

describe('IdentifiersEditor, the sources of a contact’s identifiers', () => {
	it('takes over or rejects a learned one, and allows a rejected one again', async () => {
		const rows = [
			row('iban', 'DE89370400440532013000'),
			row('email_domain', 'stadtwerke.example', 'learned'),
			row('customer_number', '4711', 'rejected')
		];
		render(IdentifiersEditor, { rows });
		expect(screen.getByText(m.identifier_learned())).toBeTruthy();
		// Each opens with its line.
		await userEvent.click(screen.getByRole('button', { name: /^stadtwerke\.example/ }));
		await userEvent.click(screen.getByRole('button', { name: m.identifier_reject() }));
		expect(screen.getAllByText(m.identifier_rejected())).toHaveLength(2);
		await userEvent.click(screen.getByRole('button', { name: /^4711/ }));
		await userEvent.click(screen.getByRole('button', { name: m.identifier_unblock() }));
		expect(screen.getAllByText(m.identifier_rejected())).toHaveLength(1);
		await userEvent.click(screen.getByRole('button', { name: m.identifier_add_short() }));
		expect(screen.getAllByRole('textbox', { name: m.identifier_value() })).toHaveLength(1);
	});
});
