import { fireEvent, render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DAY_MS } from '#lib/dates.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { scope } from '#lib/scope.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';
import FieldsPanel from './FieldsPanel.svelte';
import { formatMoney } from '#lib/i18n.ts';
import { type Routes, fakeApi, holdReads, json, noContent, problem } from '#lib/testing/api.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { settled } from '#lib/testing/time.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { goto } from '$app/navigation';
import { toast } from 'svelte-sonner';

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
		await userEvent.click(screen.getByRole('button', { name: m.create() }));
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
		await userEvent.click(screen.getByRole('button', { name: m.create() }));
		const post = fetchMock.mock.calls.map((call) => call[0]).find((call) => call.method === 'POST');
		expect(await post?.json()).toMatchObject({
			name: 'Datum',
			document_type_ids: null,
			required: true,
			required_document_type_ids: []
		});
	});

	it('offers who may only create fields no template', async () => {
		signIn('user', { roles: ['manage:fields_create'] });
		render(WithDialogs, { component: FieldsPanel });
		masterDataDialogs.open('fields');
		await screen.findByLabelText(m.field_name());
		expect(screen.getByRole('radio', { name: new RegExp(m.field_def_manual()) })).toBeTruthy();
		expect(screen.queryByRole('radio', { name: new RegExp(m.field_def_template()) })).toBeNull();
	});

	it('makes a field one that is set by hand only', async () => {
		render(WithDialogs, { component: FieldsPanel });
		masterDataDialogs.open('fields');
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'ASN');
		await userEvent.click(screen.getByRole('radio', { name: new RegExp(m.field_def_manual()) }));
		await userEvent.click(screen.getByRole('button', { name: m.create() }));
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
				since: new Date(Date.now() - 90 * DAY_MS).toISOString(),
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
		expect(screen.getByRole('button', { name: m.save() })).toBeTruthy();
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
		holdReads(fetchMock);
		await userEvent.click(within(confirm).getByRole('button', { name: m.delete_title() }));
		// Gone at once, before the list is loaded again.
		await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(screen.queryByText('Rechnungsnummer')).toBeNull();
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

describe('a field computed from a template', () => {
	const TEMPLATE = "{{ document_date | shift: '14 days' }}";
	const due = fieldOf({
		id: 'f4',
		name: 'Zahlbar bis',
		key: 'zahlbar_bis',
		data_type: 'date',
		document_type_ids: [INVOICE],
		assignment: 'template',
		template: TEMPLATE,
		document_count: 312
	});
	const requests = () => fetchMock.mock.calls.map((call) => call[0] as Request);
	const sent = (method: string, path: string) =>
		requests().find((call) => call.method === method && new URL(call.url).pathname === path);

	/** The panel with `fields`, the documents counted, a template's preview and example. */
	function serveTemplates(fields = [...FIELDS, due], more: Routes = {}) {
		serve({
			'GET /api/v1/fields': () => fields,
			'GET /api/v1/fields/f4/values': () => ({ since: null, counts: {}, latest: [] }),
			'GET /api/v1/documents/count': (_, url) => ({
				total: url.searchParams.get('field_id') ? 312 : 340
			}),
			'GET /api/v1/documents': () => ({
				items: [{ id: 'd1', title: 'Rechnung Stadtwerke', original_filename: 'r.pdf' }],
				next_cursor: null
			}),
			'POST /api/v1/templates/preview': () => ({
				used: [],
				rendered: '2026-11-25',
				read: '2026-11-25',
				missing: null,
				error: null,
				values: null
			}),
			'PATCH /api/v1/fields/f1': () => FIELDS[0],
			'PATCH /api/v1/fields/f4': () => due,
			...more
		});
	}

	async function edit(name: string) {
		render(WithDialogs, { component: FieldsPanel });
		await userEvent.click(await screen.findByRole('button', { name: m.master_edit({ name }) }));
		return screen.getByRole('dialog');
	}

	it('creates one with its template, shown with the newest document of its types', async () => {
		serveTemplates(FIELDS, { 'POST /api/v1/fields': () => json(due, 201) });
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		render(WithDialogs, { component: FieldsPanel });
		masterDataDialogs.open('fields');
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'Zahlbar bis');
		await userEvent.click(screen.getByRole('radio', { name: new RegExp(m.field_def_template()) }));
		// The description is for the model only: a template field has none to give. One set by
		// hand keeps it as a note the form shows below the field, named so.
		expect(screen.queryByLabelText(m.field_def_description())).toBeNull();
		await userEvent.click(screen.getByRole('radio', { name: new RegExp(m.field_def_manual()) }));
		expect(screen.getByLabelText(m.field_def_description_manual())).toBeTruthy();
		expect(screen.getByText(m.field_def_description_manual_hint())).toBeTruthy();
		expect(screen.queryByLabelText(m.field_def_description())).toBeNull();
		await userEvent.click(screen.getByRole('radio', { name: new RegExp(m.field_def_template()) }));
		const save = screen.getByRole('button', { name: m.create() }) as HTMLButtonElement;
		expect(save.disabled).toBe(true);
		const input = await screen.findByLabelText(m.field_def_template_label());
		await userEvent.click(input);
		await userEvent.paste(TEMPLATE);
		expect(
			await screen.findByText(m.template_preview({ title: 'Rechnung Stadtwerke' }), {
				exact: false
			})
		).toBeTruthy();
		await userEvent.click(save);
		expect(await sent('POST', '/api/v1/fields')?.json()).toMatchObject({
			name: 'Zahlbar bis',
			assignment: 'template',
			template: TEMPLATE
		});
		await vi.waitFor(() => expect(success).toHaveBeenCalledWith(m.master_created()));
		// Not saved yet: the preview asks by the data type.
		const preview = requests().find((call) => call.url.endsWith('/templates/preview'));
		expect(await preview?.clone().json()).toMatchObject({ purpose: 'field', data_type: 'text' });
	});

	it('asks with the figures before a field with values is computed from a template', async () => {
		serveTemplates(FIELDS, {
			'POST /api/v1/fields/f1/switch-preview': () => ({
				documents: 312,
				checked: 312,
				changed: 41,
				emptied: 7,
				by_person: 3
			})
		});
		const dialog = await edit('Rechnungsnummer');
		await userEvent.click(
			within(dialog).getByRole('radio', { name: new RegExp(m.field_def_template()) })
		);
		await userEvent.click(await within(dialog).findByLabelText(m.field_def_template_label()));
		await userEvent.paste('RE-{{ document_date | date: "%Y" }}');
		await userEvent.click(within(dialog).getByRole('button', { name: m.save() }));
		const ask = await screen.findByRole('alertdialog', { name: m.field_switch_title() });
		expect(within(ask).getByText('41')).toBeTruthy();
		expect(within(ask).getByText(m.field_switch_emptied())).toBeTruthy();
		expect(within(ask).getByText('3')).toBeTruthy();
		expect(sent('PATCH', '/api/v1/fields/f1')).toBeUndefined();
		await userEvent.click(within(ask).getByRole('button', { name: m.field_switch_confirm() }));
		expect(await sent('PATCH', '/api/v1/fields/f1')?.json()).toMatchObject({
			assignment: 'template',
			template: 'RE-{{ document_date | date: "%Y" }}'
		});
		await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
	});

	it('lets an admin compute it anew on every document of its types, and leads to the jobs', async () => {
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		serveTemplates(undefined, {
			'POST /api/v1/fields/f4/recompute': () => json({ documents: 340 }, 202)
		});
		const dialog = await edit('Zahlbar bis');
		expect(await within(dialog).findByText(m.field_recompute_line({ count: 340 }))).toBeTruthy();
		await userEvent.click(within(dialog).getByRole('button', { name: m.field_recompute() }));
		const ask = await screen.findByRole('alertdialog', {
			name: m.field_recompute_title({ name: 'Zahlbar bis' })
		});
		await userEvent.click(within(ask).getByRole('button', { name: m.field_recompute_confirm() }));
		await vi.waitFor(() => expect(sent('POST', '/api/v1/fields/f4/recompute')).toBeTruthy());
		await vi.waitFor(() => expect(success).toHaveBeenCalled());
		const [said, options] = success.mock.calls[0];
		expect(said).toBe(m.field_recompute_started({ name: 'Zahlbar bis', count: 340 }));
		(options as unknown as { action: { onClick: () => void } }).action.onClick();
		expect(vi.mocked(goto)).toHaveBeenCalledWith('/ui/system?tab=jobs');
		success.mockRestore();
	});

	it('shows it to who may only create fields, without changing, computing or deleting it', async () => {
		signIn('user', { roles: ['manage:fields_create'] });
		serveTemplates();
		render(WithDialogs, { component: FieldsPanel });
		await userEvent.click(
			await screen.findByRole('button', { name: m.master_view({ name: 'Zahlbar bis' }) })
		);
		const dialog = await screen.findByRole('dialog', { name: 'Zahlbar bis' });
		expect(
			within(dialog).getByText(m.master_read_only({ kinds: m.role_word_fields() }))
		).toBeTruthy();
		expect(within(dialog).getByDisplayValue('Zahlbar bis').closest('fieldset')?.disabled).toBe(
			true
		);
		const template = within(dialog).getByRole('textbox', { name: m.field_def_template_label() });
		expect(template.textContent).toContain('document_date');
		for (const action of [
			m.template_editor_open(),
			m.field_recompute(),
			m.save(),
			m.master_delete({ name: 'Zahlbar bis' }),
			m.preset_export()
		]) {
			expect(within(dialog).queryByRole('button', { name: action })).toBeNull();
		}
	});

	it('takes a stored template with spaces around it as unchanged', async () => {
		serveTemplates([...FIELDS, { ...due, template: `${TEMPLATE}\n` }]);
		const dialog = await edit('Zahlbar bis');
		// Nothing to ask before saving: "Alle neu berechnen" stays.
		expect(await within(dialog).findByRole('button', { name: m.field_recompute() })).toBeTruthy();
		await userEvent.click(within(dialog).getByRole('button', { name: m.save() }));
		await vi.waitFor(() => expect(sent('PATCH', '/api/v1/fields/f4')).toBeTruthy());
		expect(sent('POST', '/api/v1/fields/f4/switch-preview')).toBeUndefined();
	});

	it('asks to compute it anew without a figure where the documents could not be counted', async () => {
		serveTemplates(undefined, {
			'GET /api/v1/documents/count': () => problem(500)
		});
		const dialog = await edit('Zahlbar bis');
		await userEvent.click(await within(dialog).findByRole('button', { name: m.field_recompute() }));
		const ask = await screen.findByRole('alertdialog', {
			name: m.field_recompute_title({ name: 'Zahlbar bis' })
		});
		expect(within(ask).getByText(m.field_recompute_text_some())).toBeTruthy();
	});

	it('keeps the values of a template field that becomes one read, and says so', async () => {
		serveTemplates();
		const dialog = await edit('Zahlbar bis');
		// Changing the template hides "Alle neu berechnen": it computes with the saved one.
		await within(dialog).findByText(m.field_recompute_line({ count: 340 }));
		await userEvent.click(
			within(dialog).getByRole('radio', { name: new RegExp(m.field_def_auto()) })
		);
		expect(within(dialog).getByText(m.field_left_template({ count: 312 }))).toBeTruthy();
		expect(within(dialog).queryByRole('button', { name: m.field_recompute() })).toBeNull();
		await userEvent.click(within(dialog).getByRole('button', { name: m.save() }));
		const body = await sent('PATCH', '/api/v1/fields/f4')?.json();
		expect(body).toMatchObject({ assignment: 'auto' });
		expect(body).not.toHaveProperty('template');
		expect(sent('POST', '/api/v1/fields/f4/switch-preview')).toBeUndefined();
	});

	it('says in its row that Lekto computes it', async () => {
		serveTemplates();
		render(WithDialogs, { component: FieldsPanel });
		const row = (await screen.findByText('Zahlbar bis')).closest('li')!;
		expect(within(row).getByText(m.field_def_template_short(), { exact: false })).toBeTruthy();
	});

	it('shows in its tab "Werte" what Lekto computed, and why', async () => {
		serveTemplates(undefined, {
			'GET /api/v1/fields/f4/computed': () => ({
				latest: [
					{
						document_id: 'd1',
						title: 'Rechnung Stadtwerke 11/2026',
						document_date: '2026-11-11',
						value: '2026-11-25',
						computed_at: '2026-12-12T09:14:00Z',
						cause: 'change',
						changed: ['document_date', 'field:f2'],
						source: null,
						empty: null
					},
					{
						document_id: 'd2',
						title: 'Rechnung Stadtwerke 12/2026',
						document_date: null,
						value: null,
						computed_at: '2026-12-12T08:50:00Z',
						cause: 'intake',
						changed: [],
						source: null,
						empty: {
							code: 'template_field_missing',
							params: { field: 'Zahlbar bis', value: 'document_date' },
							subject: null,
							field: null,
							rule: null
						}
					}
				]
			})
		});
		const dialog = await edit('Zahlbar bis');
		const tab = await within(dialog).findByText(m.master_tab_values());
		await vi.waitFor(() => expect(tab.closest('button')?.textContent).toContain('312'));
		await userEvent.click(tab);
		// 340 documents of its types, 312 with a value.
		expect(await within(dialog).findByText('28')).toBeTruthy();
		expect(await within(dialog).findByText('Rechnung Stadtwerke 11/2026')).toBeTruthy();
		const what = m.computed_cause_change({ what: `${m.field_date()}, Betrag` });
		expect(within(dialog).getByText(what)).toBeTruthy();
		expect(within(dialog).getByText(m.computed_missing({ value: 'document_date' }))).toBeTruthy();
		// No verdicts: no model reads it.
		expect(within(dialog).queryByText(m.automation_verdict_taken())).toBeNull();
	});

	it('says how many values go with a template field deleted', async () => {
		serveTemplates();
		const dialog = await edit('Zahlbar bis');
		await userEvent.click(
			within(dialog).getByRole('button', { name: m.master_delete({ name: 'Zahlbar bis' }) })
		);
		const ask = await screen.findByRole('alertdialog');
		expect(within(ask).getByText(m.field_delete_computed({ count: 312 }))).toBeTruthy();
	});
});
