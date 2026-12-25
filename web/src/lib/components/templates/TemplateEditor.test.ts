import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi } from '#lib/testing/api.ts';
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
