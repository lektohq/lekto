import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import { shown, strength } from '#lib/testing/greyed.ts';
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

	// A card that cannot be chosen shows no hand and no hover, whether its prop or a disabled
	// fieldset around it says so (NB-04): they followed the prop only, so a card of FilingBox
	// that cannot be edited still offered itself. jsdom has no CSS: the classes are read as
	// Tailwind applies them.
	it('shows no pointer and no hover while it cannot be chosen, by its prop or a fieldset', () => {
		const fieldset = document.createElement('fieldset');
		document.body.append(fieldset);
		render(ChoiceCard, { target: fieldset, props: { name: 'scope', children: words } });
		const card = screen.getByText('Every type').closest('label')!;
		expect(shown(card, 'cursor')).toBe('cursor-pointer');
		expect(shown(card, 'bg', { hover: true })).toBe('bg-secondary/60');

		fieldset.disabled = true;
		expect(shown(card, 'cursor')).toBe('cursor-not-allowed');
		expect(shown(card, 'bg', { hover: true })).toBe('bg-card');
		fieldset.remove();

		render(ChoiceCard, { name: 'scope', disabled: true, children: words });
		const alone = screen.getByText('Every type').closest('label')!;
		expect(shown(alone, 'cursor')).toBe('cursor-not-allowed');
		expect(shown(alone, 'bg', { hover: true })).toBe('bg-card');
	});

	it('keeps its ground under the pointer while chosen', () => {
		render(ChoiceCard, { name: 'scope', checked: true, children: words });
		const card = screen.getByText('Every type').closest('label')!;
		expect(shown(card, 'bg')).toBe('bg-panel');
		expect(shown(card, 'bg', { hover: true })).toBe('bg-panel');
	});
});
