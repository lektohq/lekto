import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { fieldTypeLabel } from '#lib/fields.ts';
import { fakeApi } from '#lib/testing/api.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import TemplateEditor from './TemplateEditor.svelte';
import { previewRoutes } from '#lib/testing/templates.ts';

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
