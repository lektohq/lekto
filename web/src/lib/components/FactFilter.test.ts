import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { kindLabel } from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';
import { fakeApi, problem } from '#lib/testing/api.ts';
import { choose } from '#lib/testing/select.ts';
import FactFilter from './FactFilter.svelte';

describe('FactFilter', () => {
	it('adds a fact by its kind and value (by its reference), and lets one go', async () => {
		const asked: unknown[] = [];
		vi.stubGlobal(
			'fetch',
			fakeApi({
				'POST /api/v1/identifiers/refs': async (request) => {
					const body = await request.json();
					asked.push(body);
					if (body.value === 'kaputt') {
						return problem(422, { detail: 'not one' });
					}
					return { kind: body.kind, value: 'R1001', ref: 'UjEwMDE' };
				}
			})
		);
		const onchange = vi.fn();
		const user = userEvent.setup();
		render(FactFilter, {
			props: { facts: ['order_number'], admin: false, onchange }
		});
		expect(screen.getByText(kindLabel('order_number'))).toBeTruthy();
		const add = screen.getByRole('button', { name: m.filter_fact_add() });
		await choose(
			user,
			screen.getByRole('combobox', { name: m.facts_add_kind() }),
			'invoice_number'
		);
		const value = screen.getByRole('textbox', { name: m.facts_decide_value() });
		await user.type(value, 'kaputt');
		await user.click(add);
		expect(await screen.findByText('not one')).toBeTruthy();
		// The error belongs to the field: who lands on it hears why.
		const said = globalThis.document.getElementById(value.getAttribute('aria-describedby') ?? '');
		expect(said?.textContent).toContain('not one');
		expect(onchange).not.toHaveBeenCalled();
		await user.clear(value);
		await user.type(value, 'R-1001');
		await user.click(add);
		// The value goes to the API in a body; the filter names it by its reference only.
		await vi.waitFor(() =>
			expect(onchange).toHaveBeenLastCalledWith(['order_number', 'invoice_number:UjEwMDE'])
		);
		expect(asked.at(-1)).toEqual({ kind: 'invoice_number', value: 'R-1001' });
		await user.click(
			screen.getByRole('button', {
				name: m.filter_remove({ name: kindLabel('order_number') })
			})
		);
		expect(onchange).toHaveBeenLastCalledWith([]);
		// A person's kinds are for admins only.
		const kinds = screen.getByRole('combobox', { name: m.facts_add_kind() });
		await expect(choose(user, kinds, 'tax_id')).rejects.toThrow('no option tax_id');
	});
});
