import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { TEMPLATES_GUIDE } from '#lib/templates/guide.ts';
import { newDate } from '#lib/rules/model.ts';
import TemplateInput from './TemplateInput.svelte';
import { type Routes, fakeApi, json } from '#lib/testing/api.ts';
import { leave } from '#lib/testing/leaving.ts';
import { settled } from '#lib/testing/time.ts';

vi.mock('$app/navigation', () => import('#lib/testing/leaving.ts'));

const PAYSLIP = '0199a6c4-0000-7000-8000-0000000000e1';
let fetchMock: ReturnType<typeof fakeApi>;
const previews: Record<string, unknown>[] = [];
const listed: URL[] = [];

function field(id: string, name: string, key: string, types: string[] | null) {
	return {
		id,
		name,
		key,
		data_type: 'amount',
		document_type_ids: types,
		choices: [],
		required: false,
		required_document_type_ids: [],
		description: null,
		created_at: '2026-10-13T12:00:00Z'
	};
}

/** The preview of a template as the API gives it, kept in `previews`. */
async function preview(request: Request): Promise<Response> {
	const body = await request.json();
	previews.push(body);
	if (body.template.includes('netto')) {
		return json({
			used: [],
			rendered: null,
			missing: null,
			error: 'unknown value field.netto',
			values: null
		});
	}
	if (body.field_id && body.template === 'zwölf') {
		const unreadable = { rendered: 'zwölf', read: null, unreadable: true };
		return json({ used: [], missing: null, error: null, values: null, ...unreadable });
	}
	const values = body.document_id
		? {
				contact: 'Stadtwerke',
				'field.la_brutto': '3.650,00 EUR',
				'facts.invoice_number': 'RE-2026-0412'
			}
		: null;
	const rendered = body.document_id
		? body.template.replace('{{ field.la_brutto }}', '3.650,00 EUR')
		: null;
	const read = body.field_id && rendered ? { amount: '3650.00', currency: 'EUR' } : null;
	return json({ used: [], rendered, missing: null, error: null, values, read });
}

/** The API of the field: the fields, the documents to try a template on, the preview; `more`
 * before these. */
function serve(more: Routes = {}) {
	fetchMock = fakeApi({
		'GET /api/v1/fields': () => [
			field('f1', 'LA_Brutto', 'la_brutto', [PAYSLIP]),
			field('f2', 'Betrag', 'betrag', ['other'])
		],
		'GET /api/v1/documents': (_, url) => {
			listed.push(url);
			return {
				items: [{ id: 'd1', title: 'Lohn März', original_filename: 'lohn-03.pdf' }],
				next_cursor: null
			};
		},
		'POST /api/v1/templates/preview': preview,
		...more
	});
	vi.stubGlobal('fetch', fetchMock);
}

beforeEach(() => {
	previews.length = 0;
	listed.length = 0;
	serve();
});

describe('TemplateInput', () => {
	it('is red with the reason when the server finds the template invalid', async () => {
		render(TemplateInput, {
			id: 'title',
			maxlength: 500,
			label: 'Title',
			value: '{{ field.netto }}'
		});
		await waitFor(() => expect(screen.getByText('unknown value field.netto')).toBeTruthy());
		expect(screen.getByLabelText('Title').getAttribute('aria-invalid')).toBe('true');
		// Checked without a document: a rule's template may use every field.
		expect(previews.at(-1)).toEqual({
			template: '{{ field.netto }}',
			document_type_id: null,
			purpose: 'rule'
		});
	});

	it('stays red while it has the focus: the focus does not take the colour of the frame', async () => {
		const frame = () =>
			document.querySelector<HTMLElement>('[data-slot="template-editor"]')!.className.split(' ');
		const view = render(TemplateInput, { id: 'title', maxlength: 500, label: 'Title', value: '' });
		expect(frame()).toContain('focus-within:border-ring');
		expect(frame()).not.toContain('focus-within:border-destructive');
		await view.rerender({ invalid: true });
		expect(frame()).toContain('border-destructive');
		expect(frame()).toContain('focus-within:border-destructive');
		expect(frame()).toContain('focus-within:ring-destructive/20');
	});

	it('keeps the verdict on the newest template when an older answer arrives late', async () => {
		let answerSlow!: () => void;
		const slow = new Promise<void>((resolve) => (answerSlow = resolve));
		serve({
			'POST /api/v1/templates/preview': async (request) => {
				const body = await request.clone().json();
				if (body.template !== 'slow') return preview(request);
				previews.push(body);
				await slow;
				return { used: [], rendered: null, missing: null, error: 'late error', values: null };
			}
		});
		const props = { id: 'title', maxlength: 500, label: 'Title' };
		const { rerender } = render(TemplateInput, { ...props, value: 'slow' });
		await waitFor(() => expect(previews.at(-1)?.template).toBe('slow'));
		await rerender({ ...props, value: 'fast' });
		await waitFor(() => expect(previews.at(-1)?.template).toBe('fast'));
		// The newest template is fine; the verdict on the one before must not overwrite that.
		answerSlow();
		await settled();
		expect(screen.queryByText('late error')).toBeNull();
		expect(screen.getByLabelText('Title').getAttribute('aria-invalid')).not.toBe('true');
	});

	it('asks for no fields when the page gives them', async () => {
		const user = userEvent.setup();
		render(TemplateInput, {
			id: 'title',
			maxlength: 500,
			label: 'Title',
			value: '',
			fields: [field('f3', 'Netto', 'netto', null)] as unknown as FieldDefinition[]
		});
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		const row = await within(sheet).findByRole('button', {
			name: m.template_insert({ name: 'Netto' })
		});
		// The focus shows as the ring every target has, and a finger hits a row and a filter on a
		// phone: the row 44 px tall, the filter with the hit area of a small button.
		expect(row.className).not.toContain('outline-none');
		expect(row.className.split(' ')).toContain('max-sm:min-h-11');
		expect(within(sheet).getByRole('button', { name: 'upcase' }).className).toContain(
			'max-sm:after:-inset-y-1.5'
		);
		// Its footer is a dialog's: "Abbrechen" as a ghost before the action.
		const cancel = within(sheet).getByRole('button', { name: m.cancel() });
		expect(cancel.className).toContain('hover:bg-muted');
		expect(cancel.className).not.toContain('border-border');
		const asked = fetchMock.mock.calls.map(([request]) => new URL(request.url).pathname);
		expect(asked).not.toContain('/api/v1/fields');
	});

	it('opens the editor with a document of the type, its values, and applies the draft', async () => {
		const user = userEvent.setup();
		render(TemplateInput, {
			id: 'pattern',
			maxlength: 500,
			label: m.master_title_pattern(),
			documentType: PAYSLIP,
			value: 'Lohn '
		});
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		const draft = (await within(sheet).findByLabelText(m.template_editor())) as HTMLTextAreaElement;
		expect(draft.value).toBe('Lohn ');
		// The newest document of the type is the reference; the list shows what it has.
		expect(await within(sheet).findByText('Lohn März')).toBeTruthy();
		expect(listed[0].searchParams.get('document_type_id')).toBe(PAYSLIP);
		expect(await within(sheet).findByText('3.650,00 EUR')).toBeTruthy();
		// Only the fields of the type; the facts the document shows.
		expect(within(sheet).queryByText('field.betrag')).toBeNull();
		expect(within(sheet).getByText('RE-2026-0412')).toBeTruthy();
		expect(within(sheet).queryByText('facts.order_number')).toBeNull();

		draft.setSelectionRange(5, 5);
		await user.click(
			within(sheet).getByRole('button', { name: m.template_insert({ name: 'LA_Brutto' }) })
		);
		expect(draft.value).toBe('Lohn {{ field.la_brutto }}');
		await user.click(within(sheet).getByRole('button', { name: 'upcase' }));
		expect(draft.value).toBe('Lohn {{ field.la_brutto | upcase }}');
		expect(await within(sheet).findByText(m.template_preview({ title: 'Lohn März' }))).toBeTruthy();
		await waitFor(() =>
			expect(previews.at(-1)).toEqual({
				template: 'Lohn {{ field.la_brutto | upcase }}',
				document_id: 'd1',
				document_type_id: PAYSLIP,
				purpose: 'rule'
			})
		);

		await user.click(within(sheet).getByRole('button', { name: m.template_editor_apply() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect((screen.getByLabelText(m.master_title_pattern()) as HTMLTextAreaElement).value).toBe(
			'Lohn {{ field.la_brutto | upcase }}'
		);
	});

	it('offers a new type the fields it is created with, besides the global ones', async () => {
		// A type and its fields are created together, so its pattern may name them.
		const user = userEvent.setup();
		render(TemplateInput, {
			id: 'pattern',
			maxlength: 500,
			label: m.master_title_pattern(),
			documentType: null,
			extraFields: ['f2'],
			value: ''
		});
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		expect(
			await within(sheet).findByRole('button', { name: m.template_insert({ name: 'Betrag' }) })
		).toBeTruthy();
		expect(
			within(sheet).queryByRole('button', { name: m.template_insert({ name: 'LA_Brutto' }) })
		).toBeNull();
	});

	it('links the documentation of templates from the editor', async () => {
		const user = userEvent.setup();
		render(TemplateInput, {
			id: 'pattern',
			maxlength: 500,
			label: m.master_title_pattern(),
			value: ''
		});
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		const link = within(sheet).getByRole('link', { name: m.template_guide() });
		expect(link.getAttribute('href')).toBe(TEMPLATES_GUIDE);
		expect(link.getAttribute('target')).toBe('_blank');
		expect(link.getAttribute('rel')).toContain('noopener');
	});

	it('drops the draft when the editor is cancelled', async () => {
		const user = userEvent.setup();
		render(TemplateInput, { id: 'reason', maxlength: 500, label: 'Reason', value: 'Check' });
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		const draft = (await within(sheet).findByLabelText(m.template_editor())) as HTMLTextAreaElement;
		await user.type(draft, ' it');
		await user.click(within(sheet).getByRole('button', { name: m.cancel() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect((screen.getByLabelText('Reason') as HTMLTextAreaElement).value).toBe('Check');
	});

	it('asks before Escape drops a changed draft, and keeps it on "Abbrechen" of the question', async () => {
		const user = userEvent.setup();
		render(TemplateInput, { id: 'reason', maxlength: 500, label: 'Reason', value: 'Check' });
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		const draft = (await within(sheet).findByLabelText(m.template_editor())) as HTMLTextAreaElement;
		await user.type(draft, ' it');
		await user.keyboard('{Escape}');
		const asked = await screen.findByRole('alertdialog', { name: m.unsaved_title() });
		await user.click(within(asked).getByRole('button', { name: m.cancel() }));
		await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
		// The editor is still there, with the draft.
		expect(draft.value).toBe('Check it');

		await user.keyboard('{Escape}');
		const again = await screen.findByRole('alertdialog', { name: m.unsaved_title() });
		await user.click(within(again).getByRole('button', { name: m.unsaved_discard() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect((screen.getByLabelText('Reason') as HTMLTextAreaElement).value).toBe('Check');
	});

	it('asks before leaving the page drops a changed draft; one as it was closes', async () => {
		const user = userEvent.setup();
		const documents = new URL('http://lekto/ui/documents');
		render(TemplateInput, { id: 'reason', maxlength: 500, label: 'Reason', value: 'Check' });
		// Closed, its empty draft is nothing to ask about.
		expect(leave(documents)).toBe(false);
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		await user.type(await within(sheet).findByLabelText(m.template_editor()), ' it');
		expect(leave(documents, { type: 'popstate', delta: -1 })).toBe(true);
		const asked = await screen.findByRole('alertdialog', { name: m.unsaved_title() });
		await user.click(within(asked).getByRole('button', { name: m.cancel() }));
		expect(screen.getByRole('dialog')).toBeTruthy();

		await user.click(within(sheet).getByRole('button', { name: m.cancel() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		await user.click(screen.getByRole('button', { name: m.template_editor_open() }));
		await screen.findByRole('dialog');
		expect(leave(documents, { type: 'popstate', delta: -1 })).toBe(false);
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
	});

	it('closes the editor at once on Escape while the draft is as it was', async () => {
		const user = userEvent.setup();
		render(TemplateInput, { id: 'reason', maxlength: 500, label: 'Reason', value: 'Check' });
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		await screen.findByRole('dialog');
		await user.keyboard('{Escape}');
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(screen.queryByRole('alertdialog')).toBeNull();
	});
});

describe('a template that sets a field', () => {
	const amount = field('f1', 'LA_Brutto', 'la_brutto', null) as unknown as FieldDefinition;

	it('is red when text that uses no value cannot be read as the field', async () => {
		render(TemplateInput, {
			props: { id: 'v', maxlength: 500, label: 'Value', value: 'zwölf', target: amount }
		});
		const message = m.template_unreadable({ type: m.field_def_type_amount() });
		await waitFor(() => expect(screen.getByText(message)).toBeTruthy());
		expect(previews.at(-1)).toMatchObject({ template: 'zwölf', field_id: 'f1' });
	});

	it('shows in the editor what the field gets from the reference document', async () => {
		const user = userEvent.setup();
		render(TemplateInput, {
			props: {
				id: 'v',
				maxlength: 500,
				label: 'Value',
				value: '{{ field.la_brutto }}',
				target: amount,
				fields: [amount]
			}
		});
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		const read = m.template_read({ type: m.field_def_type_amount() });
		expect(await within(sheet).findByText(read, { exact: false })).toBeTruthy();
		expect(previews.at(-1)).toMatchObject({ document_id: 'd1', field_id: 'f1' });
	});
});

describe("a template field's template", () => {
	const types = [
		{ id: PAYSLIP, key: 'lohnabrechnung', name: 'Lohnabrechnung' },
		{ id: 'contract', key: 'vertrag', name: 'Vertrag', relation_target: true }
	];
	// Not saved yet: no id; the preview asks by its data type.
	const due = {
		...field('', 'Fällig', 'faellig', [PAYSLIP]),
		data_type: 'date',
		assignment: 'template'
	} as unknown as FieldDefinition;
	const brutto = {
		...field('f1', 'LA_Brutto', 'la_brutto', null),
		assignment: 'template'
	} as unknown as FieldDefinition;

	it('is previewed by its data type, with the documents of its types and what it sees of others', async () => {
		const user = userEvent.setup();
		render(TemplateInput, {
			props: {
				id: 'v',
				maxlength: 4000,
				label: 'Template',
				value: "{{ document_date | shift: '14 days' }}",
				purpose: 'field',
				target: due,
				types,
				documentTypes: [PAYSLIP],
				fields: [brutto]
			}
		});
		await waitFor(() =>
			expect(previews.at(-1)).toMatchObject({ purpose: 'field', data_type: 'date' })
		);
		expect(previews.at(-1)).not.toHaveProperty('field_id');
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		expect(await within(sheet).findByText('Lohn März')).toBeTruthy();
		expect(listed[0].searchParams.getAll('document_type_id')).toEqual([PAYSLIP]);
		// A computed field is marked; the series and the related documents have their sections.
		const row = within(sheet).getByRole('button', {
			name: m.template_insert({ name: 'LA_Brutto' })
		});
		expect(within(row).getByText(m.field_computed())).toBeTruthy();
		expect(within(sheet).getByText('series.previous.field.la_brutto')).toBeTruthy();
		// Documents refer to a contract: it is offered without the reference having one.
		expect(within(sheet).getByText('related.vertrag.title')).toBeTruthy();
		expect(within(sheet).queryByText('related.lohnabrechnung.title')).toBeNull();
		await user.click(
			within(sheet).getByRole('button', {
				name: m.template_insert({ name: m.template_value_related_list({ type: 'Vertrag' }) })
			})
		);
		expect(
			((await within(sheet).findByLabelText(m.template_editor())) as HTMLTextAreaElement).value
		).toContain('{{ related_list.vertrag }}');
		expect(within(sheet).getByRole('button', { name: 'end_of' })).toBeTruthy();
	});

	it('reads its own value only in the document before in the series', async () => {
		const user = userEvent.setup();
		const counter = {
			...field('f9', 'Zähler', 'zaehler', [PAYSLIP]),
			assignment: 'template'
		} as unknown as FieldDefinition;
		const term = field('f7', 'Laufzeit', 'laufzeit', ['contract']) as unknown as FieldDefinition;
		render(TemplateInput, {
			props: {
				id: 'v',
				maxlength: 4000,
				label: 'Template',
				value: '{{ series.previous.field.zaehler }}',
				purpose: 'field',
				target: counter,
				types,
				documentType: PAYSLIP,
				documentTypes: [PAYSLIP],
				fields: [counter, brutto, term]
			}
		});
		await user.click(await screen.findByRole('button', { name: m.template_editor_open() }));
		const sheet = await screen.findByRole('dialog');
		expect(await within(sheet).findByText('series.previous.field.zaehler')).toBeTruthy();
		const insert = (name: string) =>
			within(sheet).queryByRole('button', { name: m.template_insert({ name }) });
		expect(insert('Zähler')).toBeNull();
		expect(insert('LA_Brutto')).toBeTruthy();
		// The one before has the fields of its types; a contract's are those of a related one.
		expect(within(sheet).queryByText('series.previous.field.laufzeit')).toBeNull();
	});

	it('previews with the sample of the trigger date, the newest document without one', async () => {
		const sample = {
			document_id: 'd9',
			title: 'Pachtvertrag',
			day: '2027-01-20',
			reached: '2027-01-06',
			passed: false
		};
		const date = { ...newDate(), base: 'document_date' as const };
		const props = {
			id: 'title',
			maxlength: 500,
			label: 'Title',
			value: 'Hallo',
			example: true,
			date
		};
		const { rerender } = render(TemplateInput, { ...props, sample });
		await waitFor(() => expect(previews.at(-1)).toMatchObject({ document_id: 'd9' }));
		expect(await screen.findByText(m.template_preview({ title: 'Pachtvertrag' }))).toBeTruthy();
		await rerender({ sample: null });
		await waitFor(() => expect(previews.at(-1)).toMatchObject({ document_id: 'd1' }));
		expect(await screen.findByText(m.template_preview({ title: 'Lohn März' }))).toBeTruthy();
	});
});
