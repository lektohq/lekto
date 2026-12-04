import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import { strength } from '#lib/testing/greyed.ts';
import ChoiceCard from './ChoiceCard.svelte';

const words = createRawSnippet(() => ({ render: () => '<span>Every type</span>' }));

describe('ChoiceCard', () => {
	it('is the label of its radio: a click anywhere chooses it', async () => {
		const onchange = vi.fn();
		render(ChoiceCard, { name: 'scope', checked: false, onchange, children: words });
		const radio = screen.getByRole('radio', { name: 'Every type' }) as HTMLInputElement;
		await userEvent.click(screen.getByText('Every type'));
		expect(onchange).toHaveBeenCalledOnce();
		expect(radio.checked).toBe(true);
	});

	it('cannot be chosen when disabled', async () => {
		const onchange = vi.fn();
		render(ChoiceCard, { name: 'scope', disabled: true, onchange, children: words });
		await userEvent.click(screen.getByText('Every type'));
		expect(onchange).not.toHaveBeenCalled();
		expect(screen.getByRole('radio')).toHaveProperty('disabled', true);
	});

	// web/DESIGN.md, "Components": greyed at half, and once (NB-04). The card dimmed itself to
	// 70 % and its radio dimmed once more inside it, to about 35 %.
	it('greys whole, once and at half, while it cannot be chosen', () => {
		render(ChoiceCard, { name: 'scope', disabled: true, children: words });
		const card = screen.getByText('Every type').closest('label')!;
		expect(strength(screen.getByRole('radio'), card)).toBe(0.5);
		expect(strength(screen.getByText('Every type'), card)).toBe(0.5);
	});

	it('greys the same in a disabled fieldset, and not at all while it can be chosen', () => {
		const fieldset = document.createElement('fieldset');
		fieldset.disabled = true;
		document.body.append(fieldset);
		render(ChoiceCard, { target: fieldset, props: { name: 'scope', children: words } });
		const card = screen.getByText('Every type').closest('label')!;
		expect(strength(screen.getByRole('radio'), card)).toBe(0.5);
		expect(strength(screen.getByText('Every type'), card)).toBe(0.5);

		fieldset.disabled = false;
		expect(strength(screen.getByRole('radio'), card)).toBe(1);
		expect(strength(screen.getByText('Every type'), card)).toBe(1);
		fieldset.remove();
	});
});
