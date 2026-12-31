import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { DAY_MS } from '#lib/dates.ts';
import { formatMoney } from '#lib/i18n.ts';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { calls, fakeApi, held, problem, sentTo, type Routes } from '#lib/testing/api.ts';
import {
	AMOUNT,
	FIELDS,
	fieldRoutes,
	INVOICE,
	noValues,
	NUMBER,
	REMINDER
} from '#lib/testing/fields.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { testPage } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { previewRoutes } from '#lib/testing/templates.ts';
import { settled } from '#lib/testing/time.ts';
import WithDialogs from '#lib/testing/WithDialogs.svelte';
import { left } from '#lib/testing/layers.ts';
import FieldDialog from './FieldDialog.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

let fetchMock: ReturnType<typeof fakeApi>;

function serve(more: Routes = {}) {
	fetchMock = fakeApi(fieldRoutes(more));
	vi.stubGlobal('fetch', fetchMock);
}

/** The editor of `field`, or of a new one, as the page of the master data opens it. */
function open(field?: FieldDefinition) {
	render(WithDialogs);
	masterDataDialogs.open('fields', field);
}

beforeEach(() => {
	testPage.url = new URL('http://lekto/ui/admin/master-data?tab=fields');
	vi.mocked(goto).mockReset();
	signIn('admin', { id: 'admin', username: 'admin' });
	serve();
});

afterEach(() => {
	masterDataDialogs.close();
	session.clear();
});

describe('the editor of a field', () => {
	it('moves a field by its position', async () => {
		open(AMOUNT);
		const position = await screen.findByLabelText(m.field_def_position());
		expect((position as HTMLInputElement).value).toBe('5');
		await userEvent.clear(position);
		await userEvent.type(position, '-2');
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(await sentTo(fetchMock, 'PATCH /api/v1/fields/f2')).toMatchObject({ position: -2 });
	});

	// Dialog, tab, search and popover one after another: the longest of these under load.
	it('makes a field required for one of its types', async () => {
		open();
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
		expect(await sentTo(fetchMock, 'POST /api/v1/fields')).toEqual({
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
		open();
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'Datum');
		await userEvent.click(screen.getByRole('button', { name: new RegExp(`^${m.master_types()}`) }));
		expect((screen.getByLabelText(m.field_def_scope_global()) as HTMLInputElement).checked).toBe(
			true
		);
		await userEvent.click(screen.getByRole('switch', { name: m.field_def_required_everywhere() }));
		await userEvent.click(screen.getByRole('button', { name: m.create() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/fields')).toMatchObject({
			name: 'Datum',
			document_type_ids: null,
			required: true,
			required_document_type_ids: []
		});
	});

	it('requires a field of some types for these alone, whatever was chosen for every type', async () => {
		open(NUMBER);
		await userEvent.click(
			await screen.findByRole('button', { name: new RegExp(`^${m.master_types()}`) })
		);
		await userEvent.click(screen.getByLabelText(m.field_def_scope_global()));
		await userEvent.click(screen.getByRole('switch', { name: m.field_def_required_everywhere() }));
		await userEvent.click(screen.getByLabelText(m.field_def_scope_some()));
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(await sentTo(fetchMock, 'PATCH /api/v1/fields/f1')).toMatchObject({
			document_type_ids: [INVOICE, REMINDER],
			required: false,
			required_document_type_ids: [INVOICE]
		});
	});

	it('offers who may only create fields no template', async () => {
		signIn('user', { roles: ['manage:fields_create'] });
		open();
		await screen.findByLabelText(m.field_name());
		expect(screen.getByRole('radio', { name: new RegExp(m.field_def_manual()) })).toBeTruthy();
		expect(screen.queryByRole('radio', { name: new RegExp(m.field_def_template()) })).toBeNull();
	});

	it('makes a field one that is set by hand only', async () => {
		open();
		await userEvent.type(await screen.findByLabelText(m.field_name()), 'ASN');
		await userEvent.click(screen.getByRole('radio', { name: new RegExp(m.field_def_manual()) }));
		await userEvent.click(screen.getByRole('button', { name: m.create() }));
		expect(await sentTo(fetchMock, 'POST /api/v1/fields')).toMatchObject({
			name: 'ASN',
			assignment: 'manual'
		});
	});

	it('shows what belongs in a field and lets an admin change it', async () => {
		const hint = 'Die Nummer, unter der die Rechnung geführt wird';
		open(NUMBER);
		// The key templates use stands in the editor.
		expect(
			within(await screen.findByRole('dialog')).getByText('field.rechnungsnummer')
		).toBeTruthy();
		const description = screen.getByLabelText(m.field_def_description()) as HTMLTextAreaElement;
		expect(description.value).toBe(hint);
		await userEvent.clear(description);
		await userEvent.type(description, 'Rechnungsnummer, nicht die Kundennummer');
		await userEvent.click(screen.getByRole('button', { name: m.save() }));
		expect(await sentTo(fetchMock, 'PATCH /api/v1/fields/f1')).toMatchObject({
			description: 'Rechnungsnummer, nicht die Kundennummer'
		});
	});

	it('says that rules are paused where an option goes or is renamed, not where one comes', async () => {
		const billed = fieldOf({
			id: 'f6',
			name: 'Abrechnung',
			key: 'abrechnung',
			data_type: 'choice',
			choices: ['monatlich', 'jährlich']
		});
		serve({ 'GET /api/v1/fields/f6/values': noValues });
		open(billed);
		const options = await screen.findByLabelText(m.field_def_choices());
		await userEvent.type(options, '{Enter}quartalsweise');
		expect((options as HTMLTextAreaElement).value).toBe('monatlich\njährlich\nquartalsweise');
		expect(screen.queryByText(m.field_def_choices_removed())).toBeNull();
		await userEvent.clear(options);
		await userEvent.type(options, 'monatlich{Enter}im Jahr');
		expect(screen.getByText(m.field_def_choices_removed())).toBeTruthy();
	});

	it('keeps what is typed for a field an import makes while its preview is asked for again', async () => {
		const ontake = vi.fn();
		const draft = () => ({ field: { ...NUMBER, id: '' }, ontake });
		const { rerender } = render(FieldDialog, {
			open: true,
			types: [],
			draft: draft(),
			onsaved: vi.fn()
		});
		const description = screen.getByLabelText(m.field_def_description()) as HTMLTextAreaElement;
		await userEvent.clear(description);
		await userEvent.type(description, 'Nicht die Kundennummer');
		await rerender({ draft: draft() });
		expect(description.value).toBe('Nicht die Kundennummer');
		await userEvent.click(screen.getByRole('button', { name: m.preset_draft_take() }));
		await waitFor(() =>
			expect(ontake).toHaveBeenCalledWith(
				expect.objectContaining({ description: 'Nicht die Kundennummer' })
			)
		);
	});

	it('hands an import the options typed for its choice field', async () => {
		const ontake = vi.fn();
		const field = { ...NUMBER, id: '', data_type: 'choice' as const, choices: ['monatlich'] };
		render(FieldDialog, { open: true, types: [], draft: { field, ontake }, onsaved: vi.fn() });
		await userEvent.type(
			screen.getByLabelText(m.field_def_choices()),
			'{Enter}{Enter}  im Jahr  {Enter}'
		);
		await userEvent.click(screen.getByRole('button', { name: m.preset_draft_take() }));
		await waitFor(() =>
			expect(ontake).toHaveBeenCalledWith(
				expect.objectContaining({ data_type: 'choice', choices: ['monatlich', 'im Jahr'] })
			)
		);
	});

	it('shows in a tab of its editor what people did with the values read for a field', async () => {
		const amount = { amount: '227.90', currency: 'EUR' };
		const latest = {
			document_id: 'd1',
			title: 'Hotelrechnung August',
			document_date: '2026-08-14',
			verdict: 'corrected',
			decided_at: '2026-12-01T10:00:00Z',
			read: amount,
			kept: { ...amount, amount: '237.90' },
			quote: 'Zwischensumme 227,90'
		};
		const taken = { ...latest, verdict: 'taken', kept: amount, quote: null };
		serve({
			'GET /api/v1/fields/f1/values': () => ({
				since: new Date(Date.now() - 90 * DAY_MS).toISOString(),
				counts: { taken: 7, corrected: 2 },
				latest: [latest, { ...taken, document_id: 'd2', title: 'Hotelrechnung Juli' }]
			})
		});
		open(NUMBER);
		const dialog = await screen.findByRole('dialog');
		const tab = await within(dialog).findByText(m.master_tab_values());
		expect(tab.closest('button')?.textContent).toContain('9');
		await userEvent.click(tab);
		expect(within(dialog).getByText(m.field_values_title())).toBeTruthy();
		expect(within(dialog).getByText(m.field_values_since({ days: '90' }))).toBeTruthy();
		expect(within(dialog).getByText('Zwischensumme 227,90')).toBeTruthy();
		expect(within(dialog).getByText(m.field_values_to())).toBeTruthy();
		// What was read comes first, what a person kept after the arrow.
		const written = within(dialog).getByText(m.field_values_to()).parentElement?.textContent ?? '';
		const read = written.indexOf(formatMoney('227.90', 'EUR'));
		expect(read).toBeGreaterThanOrEqual(0);
		expect(written.indexOf(formatMoney('237.90', 'EUR'))).toBeGreaterThan(read);
		// Each opens its document in the Beam, among those of the others.
		await userEvent.click(
			within(dialog).getByRole('button', {
				name: m.beam_open_named({ title: 'Hotelrechnung Juli' })
			})
		);
		expect(vi.mocked(goto).mock.lastCall?.[1]).toMatchObject({
			state: { beam: { ids: ['d1', 'd2'], index: 1, from: 'Rechnungsnummer' } }
		});
	});

	it('shows the values of the field the editor is open for, not of an earlier one', async () => {
		const late = held();
		serve({ 'GET /api/v1/fields/f1/values': late.route });
		open(NUMBER);
		await waitFor(() => expect(late.asked).toBe(1));
		// Another field opens while the values of the first are on their way.
		masterDataDialogs.open('fields', AMOUNT);
		await screen.findByDisplayValue('Betrag');
		const dialog = await screen.findByRole('dialog');
		// The first field's are asked for once, not again as the dialog changes to the other.
		expect(late.asked).toBe(1);
		late.answer({ since: '2026-09-08T00:00:00Z', counts: { taken: 7 }, latest: [] });
		await settled();
		expect(within(dialog).queryByText(m.master_tab_values())).toBeNull();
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
		document_count: 2 // of those within the caller's reach, as the list counts them
	});
	/** The API with `fields`, the documents counted, a template's preview and example. */
	function serveTemplates(fields = [...FIELDS, due], more: Routes = {}) {
		serve({
			'GET /api/v1/fields': () => fields,
			'GET /api/v1/fields/f4/values': noValues,
			'GET /api/v1/fields/f4/documents/count': () => ({ total: 312, trashed: 0 }),
			'GET /api/v1/documents/count': () => ({ total: 340 }),
			...previewRoutes(
				{ rendered: '2026-11-25', read: '2026-11-25' },
				{ id: 'd1', title: 'Rechnung Stadtwerke' }
			),
			'PATCH /api/v1/fields/f4': () => due,
			...more
		});
	}

	async function edit(field = due) {
		open(field);
		return screen.findByRole('dialog');
	}

	/** The API with `total` documents that have a value for the field read so far, and what a
	 * template would do to those the person may read. */
	function serveValued(total: number, preview: Record<string, number>, more: Routes = {}) {
		serveTemplates(FIELDS, {
			'GET /api/v1/fields/f1/documents/count': () => ({ total, trashed: 0 }),
			'POST /api/v1/fields/f1/switch-preview': () => ({
				documents: total,
				checked: total,
				changed: 0,
				emptied: 0,
				by_person: 0,
				...preview
			}),
			...more
		});
	}

	/** Computes the field read so far from `template`, and saves. */
	async function switchTo(template: string) {
		const dialog = await edit(NUMBER);
		await userEvent.click(
			within(dialog).getByRole('radio', { name: new RegExp(m.field_def_template()) })
		);
		await userEvent.click(await within(dialog).findByLabelText(m.field_def_template_label()));
		await userEvent.paste(template);
		await userEvent.click(within(dialog).getByRole('button', { name: m.save() }));
		return dialog;
	}

	it('creates one with its template, shown with the newest document of its types', async () => {
		serveTemplates(FIELDS, { 'POST /api/v1/fields': () => due });
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		open();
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
		expect(await sentTo(fetchMock, 'POST /api/v1/fields')).toMatchObject({
			name: 'Zahlbar bis',
			assignment: 'template',
			template: TEMPLATE
		});
		await waitFor(() => expect(success).toHaveBeenCalledWith(m.master_created()));
		// Not saved yet: the preview asks by the data type.
		expect(await sentTo(fetchMock, 'POST /api/v1/templates/preview')).toMatchObject({
			purpose: 'field',
			data_type: 'text'
		});
	});

	it('asks with the figures before a field with values is computed from a template', async () => {
		serveValued(312, { changed: 41, emptied: 7, by_person: 3 });
		await switchTo('RE-{{ document_date | date: "%Y" }}');
		const ask = await screen.findByRole('alertdialog', { name: m.field_switch_title() });
		expect(
			within(ask).getByText(m.field_switch_text({ name: NUMBER.name, count: 312 }))
		).toBeTruthy();
		expect(within(ask).getByText('41')).toBeTruthy();
		expect(within(ask).getByText(m.field_switch_emptied())).toBeTruthy();
		expect(within(ask).getByText('3')).toBeTruthy();
		// Counted on all of them, so the question says no more about it.
		expect(within(ask).getByText(m.field_switch_after())).toBeTruthy();
		expect(calls(fetchMock)).not.toContain('PATCH /api/v1/fields/f1');
		await userEvent.click(within(ask).getByRole('button', { name: m.field_switch_confirm() }));
		expect(await sentTo(fetchMock, 'PATCH /api/v1/fields/f1')).toMatchObject({
			assignment: 'template',
			template: 'RE-{{ document_date | date: "%Y" }}'
		});
		await left('dialog');
	});

	it.each([
		[1, true],
		[0, false]
	])('with the values of %i documents to replace, asks before it does: %s', async (total, asks) => {
		serveValued(total, { changed: total });
		await switchTo('RE-1');
		const asked = () => screen.queryByRole('alertdialog', { name: m.field_switch_title() });
		const stored = () => calls(fetchMock).includes('PATCH /api/v1/fields/f1');
		await waitFor(() => expect(asked() !== null || stored()).toBe(true));
		expect([asked() !== null, stored()]).toEqual([asks, !asks]);
	});

	it.each([
		[
			'those the person may read',
			{ documents: 9, checked: 9 },
			() => m.field_switch_read({ count: 9 })
		],
		['the one the person may read', { documents: 1, checked: 1 }, () => m.field_switch_read_one()],
		[
			'the first of very many the person may read',
			{ documents: 250, checked: 200 },
			() => m.field_switch_read_first({ checked: 200, count: 250 })
		],
		[
			'the first of very many',
			{ documents: 312, checked: 200 },
			() => m.field_switch_checked({ checked: 200, count: 312 })
		]
	])('names every value it replaces, and says it counted on %s', async (_, preview, line) => {
		serveValued(312, { ...preview, changed: 1 });
		await switchTo('RE-1');
		const ask = await screen.findByRole('alertdialog', { name: m.field_switch_title() });
		expect(
			within(ask).getByText(m.field_switch_text({ name: NUMBER.name, count: 312 }))
		).toBeTruthy();
		expect(within(ask).getByText(m.field_switch_changed())).toBeTruthy();
		expect(within(ask).getByText(`${line()} ${m.field_switch_after()}`)).toBeTruthy();
	});

	it('asks who may read none of the documents too, with no figure of what changes', async () => {
		serveValued(312, { documents: 0, checked: 0 });
		await switchTo('RE-1');
		const ask = await screen.findByRole('alertdialog', { name: m.field_switch_title() });
		expect(
			within(ask).getByText(m.field_switch_text({ name: NUMBER.name, count: 312 }))
		).toBeTruthy();
		expect(
			within(ask).getByText(`${m.field_switch_unread()} ${m.field_switch_after()}`)
		).toBeTruthy();
		expect(within(ask).queryByText(m.field_switch_changed())).toBeNull();
		expect(calls(fetchMock)).not.toContain('PATCH /api/v1/fields/f1');
	});

	it('asks too where only a document in the trash has a value, and says so', async () => {
		serveValued(
			1,
			{ changed: 1 },
			{ 'GET /api/v1/fields/f1/documents/count': () => ({ total: 1, trashed: 1 }) }
		);
		await switchTo('RE-1');
		const ask = await screen.findByRole('alertdialog', { name: m.field_switch_title() });
		const said = m.field_switch_text_one({ name: NUMBER.name });
		expect(within(ask).getByText(`${said} ${m.field_valued_trash({ count: 1 })}`)).toBeTruthy();
		expect(calls(fetchMock)).not.toContain('PATCH /api/v1/fields/f1');
	});

	it('replaces nothing where the values could not be counted', async () => {
		serveValued(312, {}, { 'GET /api/v1/fields/f1/documents/count': () => problem(500) });
		const dialog = await switchTo('RE-1');
		expect(await within(dialog).findByRole('alert')).toBeTruthy();
		expect(screen.queryByRole('alertdialog')).toBeNull();
		expect(calls(fetchMock)).not.toContain('PATCH /api/v1/fields/f1');
	});

	it('lets an admin compute it anew on every document of its types, and leads to the jobs', async () => {
		const success = vi.spyOn(toast, 'success').mockImplementation(() => '');
		serveTemplates(undefined, {
			'POST /api/v1/fields/f4/recompute': () => ({ documents: 340 })
		});
		const dialog = await edit();
		expect(await within(dialog).findByText(m.field_recompute_line({ count: 340 }))).toBeTruthy();
		await userEvent.click(within(dialog).getByRole('button', { name: m.field_recompute() }));
		const ask = await screen.findByRole('alertdialog', {
			name: m.field_recompute_title({ name: 'Zahlbar bis' })
		});
		await userEvent.click(within(ask).getByRole('button', { name: m.field_recompute_confirm() }));
		await waitFor(() => expect(calls(fetchMock)).toContain('POST /api/v1/fields/f4/recompute'));
		await waitFor(() => expect(success).toHaveBeenCalled());
		const [said, options] = success.mock.calls[0];
		expect(said).toBe(m.field_recompute_started({ name: 'Zahlbar bis', count: 340 }));
		// It stays over what is typed meanwhile: leaving the page asks and closes it.
		const name = within(dialog).getByLabelText(m.field_name());
		await userEvent.type(name, ' neu');
		(options as unknown as { action: { onClick: () => void } }).action.onClick();
		expect(vi.mocked(goto)).toHaveBeenCalledWith('/ui/system?tab=jobs');
		await settled();
		expect(screen.getByDisplayValue('Zahlbar bis neu')).toBe(name);
		success.mockRestore();
	});

	it('shows it to who may only create fields, without changing, computing or deleting it', async () => {
		signIn('user', { roles: ['manage:fields_create'] });
		serveTemplates();
		open(due);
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
		const spaced = { ...due, template: `${TEMPLATE}\n` };
		serveTemplates([...FIELDS, spaced]);
		const dialog = await edit(spaced);
		// Nothing to ask before saving: "Alle neu berechnen" stays.
		expect(await within(dialog).findByRole('button', { name: m.field_recompute() })).toBeTruthy();
		await userEvent.click(within(dialog).getByRole('button', { name: m.save() }));
		await waitFor(() => expect(calls(fetchMock)).toContain('PATCH /api/v1/fields/f4'));
		expect(calls(fetchMock)).not.toContain('POST /api/v1/fields/f4/switch-preview');
	});

	it('asks to compute it anew without a figure where the documents could not be counted', async () => {
		serveTemplates(undefined, {
			'GET /api/v1/documents/count': () => problem(500)
		});
		const dialog = await edit();
		await userEvent.click(await within(dialog).findByRole('button', { name: m.field_recompute() }));
		const ask = await screen.findByRole('alertdialog', {
			name: m.field_recompute_title({ name: 'Zahlbar bis' })
		});
		expect(within(ask).getByText(m.field_recompute_text_some())).toBeTruthy();
	});

	it('keeps the values of a template field that becomes one read, and says so', async () => {
		serveTemplates();
		const dialog = await edit();
		// Changing the template hides "Alle neu berechnen": it computes with the saved one.
		await within(dialog).findByText(m.field_recompute_line({ count: 340 }));
		await userEvent.click(
			within(dialog).getByRole('radio', { name: new RegExp(m.field_def_auto()) })
		);
		expect(within(dialog).getByText(m.field_left_template({ count: 312 }))).toBeTruthy();
		expect(within(dialog).queryByRole('button', { name: m.field_recompute() })).toBeNull();
		await userEvent.click(within(dialog).getByRole('button', { name: m.save() }));
		const body = await sentTo(fetchMock, 'PATCH /api/v1/fields/f4');
		expect(body).toMatchObject({ assignment: 'auto' });
		expect(body).not.toHaveProperty('template');
		expect(calls(fetchMock)).not.toContain('POST /api/v1/fields/f4/switch-preview');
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
		const dialog = await edit();
		const tab = await within(dialog).findByText(m.master_tab_values());
		await waitFor(() => expect(tab.closest('button')?.textContent).toContain('312'));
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

	/** The question before the field open in `dialog` is deleted. */
	async function askToDelete(dialog: HTMLElement) {
		await userEvent.click(
			within(dialog).getByRole('button', { name: m.master_delete({ name: 'Zahlbar bis' }) })
		);
		return screen.findByRole('alertdialog');
	}

	it.each([
		{ who: 'an admin', signedIn: () => signIn('admin') },
		{
			who: 'who maintains the fields',
			signedIn: () => signIn('user', { roles: ['manage:fields'] })
		}
	])('tells $who how many values go with a template field, or stay', async ({ signedIn }) => {
		signedIn();
		serveTemplates();
		const dialog = await edit();
		await userEvent.click(
			within(dialog).getByRole('radio', { name: new RegExp(m.field_def_auto()) })
		);
		expect(await within(dialog).findByText(m.field_left_template({ count: 312 }))).toBeTruthy();
		const ask = await askToDelete(dialog);
		expect(within(ask).getByText(m.field_delete_computed({ count: 312 }))).toBeTruthy();
	});

	it('speaks of one value in the singular when one would go with the field', async () => {
		serveTemplates(undefined, {
			'GET /api/v1/fields/f4/documents/count': () => ({ total: 1, trashed: 0 })
		});
		const dialog = await edit();
		await settled();
		const ask = await askToDelete(dialog);
		expect(within(ask).getByText(m.field_delete_computed_one())).toBeTruthy();
	});

	it('tells the values in the trash apart: they go or stay as well, and no list shows them', async () => {
		serveTemplates(undefined, {
			'GET /api/v1/fields/f4/documents/count': () => ({ total: 312, trashed: 4 }),
			'GET /api/v1/fields/f4/computed': () => ({ latest: [] })
		});
		const dialog = await edit();
		await userEvent.click(await within(dialog).findByText(m.master_tab_values()));
		// Of 340 documents of its types in use, 308 have a value.
		expect((await within(dialog).findAllByText('308')).length).toBe(2);
		expect(within(dialog).getByText('32')).toBeTruthy();
		await userEvent.click(within(dialog).getByText(m.master_tab_general()));
		await userEvent.click(
			within(dialog).getByRole('radio', { name: new RegExp(m.field_def_auto()) })
		);
		const trash = m.field_valued_trash({ count: 4 });
		expect(
			within(dialog).getByText(`${m.field_left_template({ count: 312 })} ${trash}`)
		).toBeTruthy();
		const ask = await askToDelete(dialog);
		expect(
			within(ask).getByText(`${m.field_delete_computed({ count: 312 })} ${trash}`)
		).toBeTruthy();
	});

	it('names no smaller loss before the number is there', async () => {
		const slow = held();
		serveTemplates(undefined, { 'GET /api/v1/fields/f4/documents/count': slow.route });
		const ask = await askToDelete(await edit());
		expect(within(ask).getByText(m.field_delete_computed_some())).toBeTruthy();
		slow.answer({ total: 312, trashed: 0 });
		expect(await within(ask).findByText(m.field_delete_computed({ count: 312 }))).toBeTruthy();
	});

	it('names the loss of the field it is open for, not of an earlier one', async () => {
		const other = { ...due, id: 'f5', name: 'Netto', key: 'netto' };
		const late = held();
		serveTemplates([...FIELDS, due, other], {
			'GET /api/v1/fields/f4/documents/count': late.route,
			'GET /api/v1/fields/f5/documents/count': () => problem(500),
			'GET /api/v1/fields/f5/values': noValues
		});
		await edit();
		await waitFor(() => expect(late.asked).toBe(1));
		masterDataDialogs.open('fields', other);
		await screen.findByDisplayValue('Netto');
		late.answer({ total: 312, trashed: 0 });
		await settled();
		await userEvent.click(screen.getByRole('button', { name: m.master_delete({ name: 'Netto' }) }));
		const ask = await screen.findByRole('alertdialog');
		expect(within(ask).getByText(m.field_delete_computed_some())).toBeTruthy();
	});

	it('says that the number is not known where it could not be counted', async () => {
		serveTemplates(undefined, { 'GET /api/v1/fields/f4/documents/count': () => problem(500) });
		const dialog = await edit();
		await settled();
		await userEvent.click(
			within(dialog).getByRole('radio', { name: new RegExp(m.field_def_auto()) })
		);
		expect(within(dialog).getByText(m.field_left_template_some())).toBeTruthy();
		const ask = await askToDelete(dialog);
		expect(within(ask).getByText(m.field_delete_computed_some())).toBeTruthy();
	});
});
