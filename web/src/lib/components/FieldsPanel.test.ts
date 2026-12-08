import { fireEvent, render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';
import FieldsPanel from './FieldsPanel.svelte';
import { formatMoney } from '#lib/i18n.ts';
import { type Routes, fakeApi, json, noContent } from '#lib/testing/api.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { settled } from '#lib/testing/time.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { goto } from '$app/navigation';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const INVOICE = '0199a6c4-0000-7000-8000-0000000000e1';
const REMINDER = '0199a6c4-0000-7000-8000-0000000000e2';

let fetchMock: ReturnType<typeof fakeApi>;

const FIELDS = [
	fieldOf({
		id: 'f1',
		name: 'Rechnungsnummer',
		key: 'rechnungsnummer',
		document_type_ids: [INVOICE, REMINDER],
		required_document_type_ids: [INVOICE],
		description: 'Die Nummer, unter der die Rechnung geführt wird'
	}),
	fieldOf({
		id: 'f2',
		name: 'Betrag',
		key: 'betrag',
		data_type: 'amount',
		document_type_ids: [INVOICE],
		position: 5
	})
];

/** The API of the panel: the fields, the types, deleting a field; `more` before these. */
function serve(more: Routes = {}) {
	fetchMock = fakeApi({
		'GET /api/v1/fields': () => FIELDS,
		'GET /api/v1/document-types': () => [
			{ id: INVOICE, name: 'Rechnung', document_count: 3, created_at: '2026-10-13T12:00:00Z' },
			{ id: REMINDER, name: 'Mahnung', document_count: 9, created_at: '2026-10-13T12:00:00Z' }
		],
		// Saving answers with what was saved.
		'POST /api/v1/fields': () => json({ ...FIELDS[0], id: 'f3' }, 201),
		'PATCH /api/v1/fields/f1': () => FIELDS[0],
		'PATCH /api/v1/fields/f2': () => FIELDS[1],
		'DELETE /api/v1/fields/f1': () => noContent(),
		// No values read yet: the editor has no tab "Werte".
		...Object.fromEntries(
			['f1', 'f2'].map((id) => [
				`GET /api/v1/fields/${id}/values`,
				() => ({ since: '2026-09-08T00:00:00Z', counts: {}, latest: [] })
			])
		),
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	testPage.url = new URL('http://lekto/ui/admin/master-data?tab=fields');
	vi.mocked(goto).mockReset();
	signIn('admin', { id: 'admin', username: 'admin' });
	serve();
});

afterEach(() => {
	masterDataDialogs.close();
	phone.override(null);
	scope.set(false);
	session.clear();
});

describe('FieldsPanel', () => {
	it('shows the types a field applies to, most documents first, and says where it is required', async () => {
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		const [first] = within(list).getAllByRole('listitem');
		const chips = [...first.querySelectorAll('.rounded-full')].map((chip) =>
			chip.textContent?.replace(/\s+/g, ' ').trim()
		);
		expect(chips).toEqual([
			`Mahnung (${m.field_def_optional_short()})`,
			`Rechnung (${m.field_def_required_short()})`
		]);
		// Filled where required, outlined where optional.
		const [optional, required] = first.querySelectorAll('.rounded-full');
		expect(optional.className).toContain('border');
		expect(optional.className).not.toContain('bg-secondary');
		expect(required.className).toContain('bg-secondary');
	});

	it('marks a field of every type with one chip', async () => {
		serve({
			'GET /api/v1/fields': () => [
				fieldOf({ id: 'f9', name: 'Archivnummer', data_type: 'number', required: true })
			]
		});
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		expect(
			within(list).getByText(m.field_def_all_types()).closest('.rounded-full')?.textContent
		).toContain(m.field_def_required_short());
	});

	it('leads each row with the tile of its data type', async () => {
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		const tiles = within(list)
			.getAllByRole('listitem')
			.map((row) => row.querySelector('[data-field-type]'));
		expect(tiles.map((tile) => tile?.getAttribute('data-field-type'))).toEqual(['text', 'amount']);
		expect(tiles[1]?.textContent).toContain(m.field_def_type_amount());
	});

	it('shows the data type the URL names and puts another choice there', async () => {
		testPage.url = new URL('http://lekto/ui/admin/master-data?tab=fields&data_type=amount');
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		expect(
			within(list)
				.getAllByRole('listitem')
				.map((row) => row.textContent)
		).toEqual([expect.stringContaining('Betrag')]);
		// A bar of the data types the fields have, each with how many it holds.
		const bar = screen.getByRole('group', { name: m.field_def_type() });
		const choice = (name: string) =>
			within(bar).getByRole('button', { name: new RegExp(`^${name}`) });
		expect(choice(m.field_def_type_amount()).getAttribute('aria-pressed')).toBe('true');
		expect(
			within(bar)
				.getAllByRole('button')
				.map((button) => button.textContent?.replace(/\s+/g, ' ').trim())
		).toEqual([
			`${m.field_types_all()} 2`,
			`${m.field_def_type_text()} 1`,
			`${m.field_def_type_amount()} 1`
		]);
		await fireEvent.click(choice(m.field_def_type_text()));
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?tab=fields&data_type=text', {
			reset: false
		});
		await fireEvent.click(choice(m.field_types_all()));
		expect(vi.mocked(goto)).toHaveBeenLastCalledWith('?tab=fields', { reset: false });
	});

	it('lists the fields as the API orders them and shows a position other than 0', async () => {
		render(FieldsPanel);
		const list = await screen.findByRole('list', { name: m.master_fields() });
		const rows = within(list).getAllByRole('listitem');
		expect(rows.map((row) => row.textContent)).toEqual([
			expect.stringContaining('Rechnungsnummer'),
			expect.stringContaining('Betrag')
		]);
		expect(within(rows[0]).queryByText(/Position/)).toBeNull();
		expect(within(rows[1]).getByText(m.field_def_position_short({ position: '5' }))).toBeTruthy();
	});

	it('moves a field by its position', async () => {
		render(WithDialogs, { component: FieldsPanel });
		await userEvent.click(
			await screen.findByRole('button', { name: m.master_edit({ name: 'Betrag' }) })
		);
		const position = await screen.findByLabelText(m.field_def_position());
		expect((position as HTMLInputElement).value).toBe('5');
		await userEvent.clear(position);
		await userEvent.type(position, '-2');
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls
			.map((call) => call[0])
			.find((call) => call.method === 'PATCH');
		expect(await patch?.json()).toMatchObject({ position: -2 });
	});

	// Dialog, tab, search and popover one after another: the longest of these under load.
	it('makes a field required for one of its types', async () => {
		render(WithDialogs, { component: FieldsPanel });
		await screen.findByText('Rechnungsnummer');
		masterDataDialogs.open('fields');
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'Betrag');
		// The types it applies to have a tab of their own.
		await userEvent.click(screen.getByRole('button', { name: new RegExp(`^${m.master_types()}`) }));
		await userEvent.click(screen.getByLabelText(m.field_def_scope_some()));
		expect(screen.getByText(m.field_def_no_type())).toBeTruthy();
		// The types come from a search, each then required or not.
		await userEvent.click(screen.getByRole('button', { name: m.field_def_add_type() }));
		// The popover's options are found by their text.
		await userEvent.click(
			(await screen.findByText('Mahnung', { selector: '[role="option"] span' })).closest(
				'[role="option"]'
			)!
		);
		await userEvent.click(
			screen.getByRole('switch', { name: m.assignment_required_for({ name: 'Mahnung' }) })
		);
		expect(screen.queryByRole('switch', { name: /Rechnung/ })).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		const post = fetchMock.mock.calls.map((call) => call[0]).find((call) => call.method === 'POST');
		expect(await post?.json()).toEqual({
			name: 'Betrag',
			data_type: 'text',
			description: null,
			assignment: 'auto',
			position: 0,
			document_type_ids: [REMINDER],
			required: false,
			required_document_type_ids: [REMINDER]
		});
	});

	it('makes a field of every type required in each document', async () => {
		render(WithDialogs, { component: FieldsPanel });
		masterDataDialogs.open('fields');
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'Datum');
		await userEvent.click(screen.getByRole('button', { name: new RegExp(`^${m.master_types()}`) }));
		expect((screen.getByLabelText(m.field_def_scope_global()) as HTMLInputElement).checked).toBe(
			true
		);
		await userEvent.click(screen.getByRole('switch', { name: m.field_def_required_everywhere() }));
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		const post = fetchMock.mock.calls.map((call) => call[0]).find((call) => call.method === 'POST');
		expect(await post?.json()).toMatchObject({
			name: 'Datum',
			document_type_ids: null,
			required: true,
			required_document_type_ids: []
		});
	});

	it('makes a field one that is set by hand only', async () => {
		render(WithDialogs, { component: FieldsPanel });
		masterDataDialogs.open('fields');
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'ASN');
		await userEvent.click(screen.getByLabelText(m.field_def_manual()));
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		const post = fetchMock.mock.calls.map((call) => call[0]).find((call) => call.method === 'POST');
		expect(await post?.json()).toMatchObject({ name: 'ASN', assignment: 'manual' });
	});

	it('shows what belongs in a field and lets an admin change it', async () => {
		render(WithDialogs, { component: FieldsPanel });
		const hint = 'Die Nummer, unter der die Rechnung geführt wird';
		expect(await screen.findByText(hint)).toBeTruthy();
		await userEvent.click(
			screen.getByRole('button', { name: m.master_edit({ name: 'Rechnungsnummer' }) })
		);
		// The key templates use stands in the editor.
		expect(within(screen.getByRole('dialog')).getByText('field.rechnungsnummer')).toBeTruthy();
		const description = screen.getByLabelText(m.field_def_description()) as HTMLTextAreaElement;
		expect(description.value).toBe(hint);
		await userEvent.clear(description);
		await userEvent.type(description, 'Rechnungsnummer, nicht die Kundennummer');
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		const patch = fetchMock.mock.calls
			.map((call) => call[0])
			.find((call) => call.method === 'PATCH');
		expect(await patch?.json()).toMatchObject({
			description: 'Rechnungsnummer, nicht die Kundennummer'
		});
	});

	it('shows in a tab of its editor what people did with the values read for a field', async () => {
		const amount = { amount: '227.90', currency: 'EUR' };
		serve({
			'GET /api/v1/fields/f1/values': () => ({
				since: new Date(Date.now() - 90 * 86_400_000).toISOString(),
				counts: { taken: 7, corrected: 2 },
				latest: [
					{
						document_id: 'd1',
						title: 'Hotelrechnung August',
						document_date: '2026-08-14',
						verdict: 'corrected',
						decided_at: '2026-12-01T10:00:00Z',
						read: amount,
						kept: { ...amount, amount: '237.90' },
						quote: 'Zwischensumme 227,90'
					}
				]
			})
		});
		render(WithDialogs, { component: FieldsPanel });
		await userEvent.click(
			await screen.findByRole('button', { name: m.master_edit({ name: 'Rechnungsnummer' }) })
		);
		const dialog = screen.getByRole('dialog');
		const tab = await within(dialog).findByText(m.master_tab_values());
		expect(tab.closest('button')?.textContent).toContain('9');
		await userEvent.click(tab);
		expect(within(dialog).getByText(m.field_values_title())).toBeTruthy();
		expect(within(dialog).getByText('Zwischensumme 227,90')).toBeTruthy();
		expect(within(dialog).getByText(m.field_values_to())).toBeTruthy();
		// What was read comes first, what a person kept after the arrow.
		const written = within(dialog).getByText(m.field_values_to()).parentElement?.textContent ?? '';
		const read = written.indexOf(formatMoney('227.90', 'EUR'));
		expect(read).toBeGreaterThanOrEqual(0);
		expect(written.indexOf(formatMoney('237.90', 'EUR'))).toBeGreaterThan(read);
		expect(
			within(dialog).getByRole('button', {
				name: m.beam_open_named({ title: 'Hotelrechnung August' })
			})
		).toBeTruthy();
	});

	it('shows the values of the field the editor is open for, not of an earlier one', async () => {
		const user = userEvent.setup();
		const late: ((answer: Response) => void)[] = [];
		serve({
			'GET /api/v1/fields/f1/values': () => new Promise<Response>((resolve) => late.push(resolve))
		});
		render(WithDialogs, { component: FieldsPanel });
		await user.click(
			await screen.findByRole('button', { name: m.master_edit({ name: 'Rechnungsnummer' }) })
		);
		await vi.waitFor(() => expect(late).toHaveLength(1));
		// Another field opens while the values of the first are on their way.
		masterDataDialogs.open('fields', FIELDS[1]);
		await screen.findByDisplayValue('Betrag');
		const dialog = await screen.findByRole('dialog');
		for (const answer of late)
			answer(json({ since: '2026-09-08T00:00:00Z', counts: { taken: 7 }, latest: [] }));
		await settled();
		expect(within(dialog).queryByText(m.master_tab_values())).toBeNull();
	});

	it('shows the answer of the newest load, not of the slowest', async () => {
		const field = (name: string) => fieldOf({ id: name, name, key: name.toLowerCase() });
		let slow!: (answer: Response) => void;
		serve({
			// The own fields take their time; those of all users, asked for later, come first.
			'GET /api/v1/fields': (_, url) =>
				url.searchParams.has('all_users')
					? [field('Betrag')]
					: new Promise<Response>((resolve) => (slow = resolve))
		});
		render(FieldsPanel);
		await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
		scope.set(true);
		expect(await screen.findByText('Betrag')).toBeTruthy();
		slow(json([field('Rechnungsnummer')]));
		await settled();
		expect(screen.queryByText('Rechnungsnummer')).toBeNull();
		expect(screen.getByText('Betrag')).toBeTruthy();
	});

	it('finds a field by its name, key or description', async () => {
		const { rerender } = render(FieldsPanel, { query: 'kundennummer' });
		expect(await screen.findByText(m.assignment_none_found())).toBeTruthy();
		await rerender({ query: 'geführt' });
		expect(screen.getByText('Rechnungsnummer')).toBeTruthy();
		await rerender({ query: 'field.rechnungs' });
		expect(screen.getByText('Rechnungsnummer')).toBeTruthy();
	});

	it('on a phone opens the editor with a tap on the row, which has no buttons of its own', async () => {
		phone.override(true);
		render(WithDialogs, { component: FieldsPanel });
		const name = await screen.findByText('Rechnungsnummer');
		// No pencil, no bin: the row is the button.
		expect(
			screen.queryByRole('button', { name: m.master_edit({ name: 'Rechnungsnummer' }) })
		).toBeNull();
		expect(
			screen.queryByRole('button', { name: m.master_delete({ name: 'Rechnungsnummer' }) })
		).toBeNull();
		// The key stays in the editor; the row leaves it out.
		expect(screen.queryByText('field.rechnungsnummer')).toBeNull();
		await userEvent.click(name.closest('button')!);
		expect(await screen.findByDisplayValue('Rechnungsnummer')).toBeTruthy();
		expect(screen.getByRole('button', { name: m.editor_save_short() })).toBeTruthy();
	});

	it('deletes a field from its editor, after asking', async () => {
		render(WithDialogs, { component: FieldsPanel });
		await screen.findByText('Rechnungsnummer');
		await userEvent.click(
			screen.getByRole('button', { name: m.master_edit({ name: 'Rechnungsnummer' }) })
		);
		await userEvent.click(
			await screen.findByRole('button', { name: m.master_delete({ name: 'Rechnungsnummer' }) })
		);
		const confirm = await screen.findByRole('alertdialog');
		await userEvent.click(within(confirm).getByRole('button', { name: m.delete_title() }));
		const deleted = fetchMock.mock.calls
			.map((call) => call[0])
			.find((call) => call.method === 'DELETE');
		expect(new URL(deleted!.url).pathname).toBe('/api/v1/fields/f1');
	});
	it('shows 25 fields a page, in their order', async () => {
		serve({
			'GET /api/v1/fields': () =>
				Array.from({ length: 30 }, (_, index) =>
					fieldOf({
						id: `f${index}`,
						name: `Feld ${String(index + 1).padStart(2, '0')}`,
						key: `feld_${index}`
					})
				)
		});
		render(FieldsPanel);
		expect(await screen.findByText('Feld 25')).toBeTruthy();
		expect(screen.queryByText('Feld 26')).toBeNull();
		expect(screen.getByText(m.pagination_range({ from: '1', to: '25', total: '30' }))).toBeTruthy();
	});
});
