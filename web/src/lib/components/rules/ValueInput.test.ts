// What a value of a field gives the form as it is typed or chosen.
import { fireEvent, render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import type { Value } from '#lib/rules/model.ts';
import { fieldOf } from '#lib/testing/master-data.ts';
import { choose, optionsOf, selectedValue } from '#lib/testing/select.ts';
import ValueInput from './ValueInput.svelte';

const LABEL = 'Value';

/** The input of a value of a field of `type`, holding `value`. */
function input(type: 'number' | 'amount' | 'boolean' | 'choice' | 'date', value: Value) {
	const onchange = vi.fn();
	render(ValueInput, {
		field: fieldOf({ id: 'f', name: 'x', data_type: type, choices: ['Neu'] }),
		value,
		onchange,
		label: LABEL
	});
	return onchange;
}

const field = () => screen.getByLabelText(LABEL) as HTMLInputElement;
const type = (element: HTMLElement, text: string) =>
	fireEvent.input(element, { target: { value: text } });

describe('a value of a field', () => {
	it('gives a number as the API reads it, however it is written', async () => {
		const onchange = input('number', '');
		await type(field(), '1,250');
		expect(onchange).toHaveBeenLastCalledWith('1250');
	});

	it('keeps the currency of an amount while the amount is typed', async () => {
		const onchange = input('amount', { amount: '1', currency: 'USD' });
		await type(field(), '1,250.50');
		expect(onchange).toHaveBeenLastCalledWith({ amount: '1250.50', currency: 'USD' });
		await type(screen.getByLabelText(m.field_currency()), 'chf');
		expect(onchange).toHaveBeenLastCalledWith({ amount: '1', currency: 'CHF' });
	});

	it.each([
		[true, m.value_no, false],
		[false, m.value_yes, true]
	])('turns %s into what is chosen', async (value, label, chosen) => {
		const onchange = input('boolean', value);
		await choose(userEvent.setup(), field(), label());
		expect(onchange).toHaveBeenLastCalledWith(chosen);
	});

	it('keeps a choice the field no longer offers, named so', async () => {
		input('choice', 'Alt');
		expect(selectedValue(field())).toBe('Alt');
		expect((await optionsOf(field())).map((option) => option.label)).toContain(
			`Alt (${m.rule_unknown()})`
		);
	});

	it('shows a date it cannot show as a day as the text it is', () => {
		input('date', 'today');
		expect([field().dataset.stand, field().value]).toEqual([undefined, 'today']);
	});
});
