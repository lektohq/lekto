import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import MultiPicker from './MultiPicker.svelte';

const folders = (length: number) =>
	Array.from({ length }, (_, n) => ({ value: `f${n}`, label: `Ordner ${n}` }));
const options = folders(5);
const box = (label: string) => screen.getByRole('checkbox', { name: label }) as HTMLInputElement;

describe('MultiPicker', () => {
	it('takes no more than the API does, and says so', () => {
		// 25 folders found, 20 taken: more would be refused when saving (422).
		const props = {
			options,
			selected: ['f0', 'f1'],
			onchange: vi.fn(),
			label: 'Ordner',
			max: 2,
			full: 'Höchstens 2 Ordner.'
		};
		const { rerender } = render(MultiPicker, props);
		expect(box('Ordner 2').disabled).toBe(true);
		// What is chosen can be taken back.
		expect(box('Ordner 0').disabled).toBe(false);
		expect(screen.getByText('Höchstens 2 Ordner.')).toBeTruthy();

		rerender({ ...props, selected: ['f0'] });
		expect(box('Ordner 2').disabled).toBe(false);
		expect(screen.queryByText('Höchstens 2 Ordner.')).toBeNull();
	});

	it('takes any number without a maximum', () => {
		render(MultiPicker, {
			options,
			selected: options.map((option) => option.value),
			onchange: vi.fn(),
			label: 'Werte'
		});
		expect(
			screen.getAllByRole('checkbox').every((each) => !(each as HTMLInputElement).disabled)
		).toBe(true);
	});

	it('finds one of a longer list by its words, and has no search for a short one', async () => {
		const props = { selected: [], onchange: vi.fn(), label: 'Ordner' };
		const { rerender } = render(MultiPicker, { ...props, options });
		expect(screen.queryByRole('searchbox')).toBeNull();
		await rerender({ options: folders(7) });
		await userEvent.type(screen.getByRole('searchbox', { name: m.rule_filter() }), '6 ordner');
		expect(screen.getAllByRole('checkbox')).toEqual([box('Ordner 6')]);
	});

	it('keeps a chosen one the list does not hold, named as unknown, until it is removed', async () => {
		const onchange = vi.fn();
		render(MultiPicker, { options, selected: ['gone', 'f1'], onchange, label: 'Ordner' });
		expect(screen.getByText(m.rule_unknown())).toBeTruthy();
		await userEvent.click(
			screen.getByRole('button', { name: m.rule_remove_value({ name: m.rule_unknown() }) })
		);
		expect(onchange).toHaveBeenCalledExactlyOnceWith(['f1']);
	});
});
