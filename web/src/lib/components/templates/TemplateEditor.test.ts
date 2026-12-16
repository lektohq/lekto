import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi } from '#lib/testing/api.ts';
import TemplateEditor from './TemplateEditor.svelte';

const props = { open: true, value: '', fields: [], maxlength: 500, onapply: vi.fn() };

describe('TemplateEditor', () => {
	it('offers the resubmission and its note to a rule, not to a template field', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'GET /api/v1/documents': () => ({ items: [], next_cursor: null }),
				'POST /api/v1/templates/preview': () => ({
					used: [],
					rendered: null,
					missing: null,
					error: null,
					values: null
				})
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
});
