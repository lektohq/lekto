import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { fieldTypeLabel } from '#lib/fields.ts';
import { fakeApi, held } from '#lib/testing/api.ts';
import { left } from '#lib/testing/layers.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import TemplateEditor from './TemplateEditor.svelte';
import { previewOf, previewRoutes } from '#lib/testing/templates.ts';

const props = { open: true, value: '', fields: [], maxlength: 500, onapply: vi.fn() };

describe('TemplateEditor', () => {
	it('offers the resubmission and its note to a rule, not to a template field', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...previewRoutes()
			})
		);
		const values = [
			m.template_insert({ name: m.rule_field_resubmission() }),
			m.template_insert({ name: m.template_value_resubmission_note() })
		];
		const view = render(TemplateEditor, { ...props, purpose: 'rule' });
		for (const name of values) {
			expect(await screen.findByRole('button', { name })).toBeTruthy();
		}
		view.unmount();
		render(TemplateEditor, { ...props, purpose: 'field' });
		// A value every template has, to be sure the list is there.
		expect(
			await screen.findByRole('button', {
				name: m.template_insert({ name: m.field_title() })
			})
		).toBeTruthy();
		for (const name of values) {
			expect(screen.queryByRole('button', { name })).toBeNull();
		}
	});

	it('leaves out a value and a filter the template has no room for, and says so', async () => {
		vi.stubGlobal('fetch', fakeApi({ ...previewRoutes() }));
		const failed = vi.spyOn(toast, 'error').mockImplementation(() => '');
		const onapply = vi.fn();
		const value = '{{ contact }}'.padEnd(1200, 'x');
		render(TemplateEditor, { ...props, value, maxlength: 1203, onapply });
		const user = userEvent.setup();
		await screen.findByRole('textbox', { name: m.template_editor() });
		await user.click(
			screen.getByRole('button', { name: m.template_insert({ name: m.field_title() }) })
		);
		await user.click(screen.getByRole('button', { name: 'upcase' }));
		const full = m.template_full({ max: formatNumber(1203) });
		expect(failed.mock.calls).toEqual([[full], [full]]);
		await user.click(screen.getByRole('button', { name: m.template_editor_apply() }));
		expect(onapply).toHaveBeenCalledExactlyOnceWith(value);
	});

	it('offers the answers of the steps before, and those of the task to a webhook only', async () => {
		vi.stubGlobal('fetch', fakeApi(previewRoutes()));
		const answer = m.template_insert({ name: m.template_value_step({ name: 'flow' }) });
		const token = m.template_insert({ name: m.template_value_task_token() });
		const view = render(TemplateEditor, { ...props, purpose: 'webhook', steps: ['flow'] });
		expect(await screen.findByRole('button', { name: token })).toBeTruthy();
		expect(screen.getByRole('button', { name: answer })).toBeTruthy();
		view.unmount();
		render(TemplateEditor, { ...props, purpose: 'rule', steps: ['flow'] });
		expect(await screen.findByRole('button', { name: answer })).toBeTruthy();
		expect(screen.queryByRole('button', { name: token })).toBeNull();
	});

	it('puts in a list with what joins it', async () => {
		vi.stubGlobal('fetch', fakeApi(previewRoutes()));
		render(TemplateEditor, props);
		const draft = await screen.findByRole('textbox', { name: m.template_editor() });
		await userEvent.click(
			screen.getByRole('button', { name: m.template_insert({ name: m.field_tags() }) })
		);
		expect(draft).toHaveProperty('value', "{{ tags | join: ', ' }}");
	});
});

describe('the document a template is shown with', () => {
	const sampleOf = (document_id: string, title: string) => ({
		document_id,
		title,
		day: '2027-01-20',
		reached: '2027-01-06',
		passed: false
	});

	it('is the sample of the trigger, until the person takes another or the sample changes', async () => {
		vi.stubGlobal('fetch', fakeApi(previewRoutes({}, { id: 'd1', title: 'Lohn März' })));
		const { rerender } = render(TemplateEditor, {
			...props,
			sample: sampleOf('d8', 'Pachtvertrag')
		});
		const shows = (title: string) =>
			waitFor(() =>
				expect(
					screen.getByRole('button', { name: m.template_reference_choose() }).textContent
				).toContain(title)
			);
		await shows('Pachtvertrag');
		await userEvent.click(screen.getByRole('button', { name: m.template_reference_choose() }));
		await userEvent.click(await screen.findByText('Lohn März'));
		await shows('Lohn März');
		// The same one, read anew.
		await rerender({ sample: sampleOf('d8', 'Pachtvertrag') });
		await shows('Lohn März');
		await rerender({ sample: sampleOf('d9', 'Mietvertrag') });
		await shows('Mietvertrag');
	});
});

describe('the result in the editor of a template', () => {
	const open = async (answer: Parameters<typeof previewRoutes>[0], more: object = {}) => {
		vi.stubGlobal('fetch', fakeApi(previewRoutes(answer, { id: 'd1', title: 'Lohn März' })));
		render(TemplateEditor, { props: { ...props, value: '{{ contact }}', ...more } });
		return screen.findByText(m.template_preview({ title: 'Lohn März' }));
	};

	it('says that the field cannot take what the template gives', async () => {
		const target = fieldOf({ id: 'f1', name: 'Brutto', key: 'brutto', data_type: 'amount' });
		await open({ rendered: 'zwölf', unreadable: true }, { target });
		expect(
			screen.getByText(m.template_unreadable({ type: fieldTypeLabel('amount') }))
		).toBeTruthy();
	});

	it('keeps the lines of the body of a webhook', async () => {
		await open({ rendered: '{\n  "a": 1\n}' }, { purpose: 'webhook' });
		expect(screen.getByText(/"a": 1/).closest('pre')).not.toBeNull();
	});

	it('says why a template is invalid, and marks it', async () => {
		vi.stubGlobal('fetch', fakeApi(previewRoutes({ error: 'unknown value field.netto' })));
		render(TemplateEditor, { ...props, value: '{{ field.netto }}' });
		expect(await screen.findByText('unknown value field.netto')).toBeTruthy();
		const draft = await screen.findByRole('textbox', { name: m.template_editor() });
		expect(draft.getAttribute('aria-invalid')).toBe('true');
	});

	it('is not that of the last opening while the next one waits for its own', async () => {
		const next = held();
		const routes = previewRoutes(
			async (request) => {
				const { template } = await request.json();
				return template === 'Gehalt' ? next.route() : previewOf({ rendered: 'Musterbank' });
			},
			{ id: 'd1', title: 'Lohn März' }
		);
		vi.stubGlobal('fetch', fakeApi(routes));
		const { rerender } = render(TemplateEditor, { ...props, value: '{{ contact }}' });
		expect(await screen.findByText('Musterbank')).toBeTruthy();
		await rerender({ open: false });
		await left('dialog');
		await rerender({ open: true, value: 'Gehalt' });
		await waitFor(() => expect(next.asked).toBeGreaterThan(0));
		expect(screen.queryByText('Musterbank')).toBeNull();
	});

	it('says which value the document lacks', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi(previewRoutes({ missing: 'contact' }, { id: 'd1', title: 'Lohn März' }))
		);
		render(TemplateEditor, { ...props, value: '{{ contact }}' });
		expect(
			await screen.findByText(m.template_missing({ title: 'Lohn März', value: 'contact' }))
		).toBeTruthy();
	});
});
