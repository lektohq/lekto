import { fireEvent, render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { emptyValue, FIELD_TYPES, type FieldType } from '#lib/fields.ts';
import { m } from '#lib/paraglide/messages.js';
import { choose } from '#lib/testing/select.ts';
import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
import FieldValueInput from './FieldValueInput.svelte';
import { fieldOf } from '#lib/testing/master-data.ts';

const field = (data_type: FieldDefinition['data_type'], choices: string[] = []) =>
	fieldOf({ id: 'f1', name: 'Betrag', data_type, choices });

/** The text of what the control with `id` is described by. */
const said = () =>
	document.getElementById(
		document.getElementById('field-f1')?.getAttribute('aria-describedby') ?? ''
	)?.textContent;

describe('FieldValueInput', () => {
	it.each([
		['text', 'abc'],
		['number', '12'],
		['amount', { amount: '12', currency: 'EUR' }],
		['boolean', 'true'],
		['choice', 'a'],
		['date', '2026-10-01']
	] as const)('ties the error below a %s field to the field', (type, given) => {
		// Held in `$state` as a form holds it: an amount's parts are bound one by one.
		const value = $state(structuredClone(given));
		const { unmount } = render(FieldValueInput, {
			field: field(type, ['a', 'b']),
			value,
			id: 'field-f1',
			error: 'Das passt nicht.'
		});
		expect(screen.getByRole('alert').textContent).toContain('Das passt nicht.');
		expect(said()).toContain('Das passt nicht.');
		unmount();
	});

	it('names nothing to describe a field without an error', () => {
		render(FieldValueInput, { field: field('text'), value: 'abc', id: 'field-f1' });
		expect(document.getElementById('field-f1')?.hasAttribute('aria-describedby')).toBe(false);
	});
});

type User = ReturnType<typeof userEvent.setup>;

const control = () => document.getElementById('field-f1') as HTMLInputElement;

/** For each data type: how a value is put in from empty, and what the form then holds. */
const ENTRIES: Record<FieldType, { enter: (user: User) => Promise<unknown>; value: unknown }> = {
	text: { enter: (user) => user.type(control(), 'abc'), value: 'abc' },
	number: { enter: (user) => user.type(control(), '12,5'), value: '12,5' },
	amount: {
		enter: async (user) => {
			await user.type(control(), '12,50');
			const currency = screen.getByLabelText(m.field_currency());
			await user.clear(currency);
			await user.type(currency, 'chf');
		},
		value: { amount: '12,50', currency: 'chf' }
	},
	date: {
		enter: async () => fireEvent.input(control(), { target: { value: '2026-10-01' } }),
		value: '2026-10-01'
	},
	boolean: { enter: (user) => choose(user, control(), m.value_yes()), value: 'true' },
	choice: { enter: (user) => choose(user, control(), 'b'), value: 'b' },
	link: {
		enter: (user) => user.type(control(), 'https://muster.example'),
		value: 'https://muster.example'
	},
	period: {
		enter: async () => {
			const from = m.field_period_from();
			const to = m.field_period_to();
			await fireEvent.input(screen.getByLabelText(from), { target: { value: '2026-01-01' } });
			await fireEvent.input(screen.getByLabelText(to), { target: { value: '2026-03-31' } });
		},
		value: { start: '2026-01-01', end: '2026-03-31' }
	}
};

/** The input of a field of `type`, empty, as a form holds it. */
function entry(type: FieldType, disabled = false) {
	const props = $state({
		field: field(type, ['a', 'b']),
		value: emptyValue(type),
		id: 'field-f1',
		disabled
	});
	render(FieldValueInput, props);
	return props;
}

describe('entering the value of a field', () => {
	it.each(FIELD_TYPES)('holds what was entered: %s', async (type) => {
		const props = entry(type);
		await ENTRIES[type].enter(userEvent.setup());
		expect(props.value).toEqual(ENTRIES[type].value);
	});

	it.each(FIELD_TYPES)('takes nothing while it is off: %s', (type) => {
		entry(type, true);
		const controls = [...document.querySelectorAll<HTMLInputElement>('input, button')];
		expect(controls.length).toBeGreaterThan(0);
		expect(controls.filter((each) => !each.disabled)).toEqual([]);
	});
});
