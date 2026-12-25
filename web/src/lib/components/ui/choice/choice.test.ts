import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it } from 'vitest';
import { strength } from '#lib/testing/greyed.ts';
import Choice from './choice.svelte';

const words = createRawSnippet(() => ({ render: () => '<span>Muster Versicherung</span>' }));

describe('Choice', () => {
	// web/DESIGN.md, "Components": what cannot be chosen greys at half, and once.
	it('greys box and text once, at half, while it cannot be chosen', () => {
		render(Choice, { type: 'radio', name: 'contact', disabled: true, children: words });
		const label = screen.getByText('Muster Versicherung').closest('label')!;
		expect(strength(screen.getByRole('radio'), label)).toBe(0.5);
		expect(strength(screen.getByText('Muster Versicherung'), label)).toBe(0.5);
	});

	it('stands at full strength while it can be chosen', () => {
		render(Choice, { type: 'radio', name: 'contact', children: words });
		const label = screen.getByText('Muster Versicherung').closest('label')!;
		expect(strength(screen.getByRole('radio'), label)).toBe(1);
		expect(strength(screen.getByText('Muster Versicherung'), label)).toBe(1);
	});

	it('takes its value into the group and out of it again, the others stay', async () => {
		let chosen = ['read'];
		render(Choice, {
			value: 'write',
			get group() {
				return chosen;
			},
			set group(next: string[]) {
				chosen = next;
			},
			children: words
		});
		await userEvent.click(screen.getByRole('checkbox'));
		expect(chosen).toEqual(['read', 'write']);
		await userEvent.click(screen.getByRole('checkbox'));
		expect(chosen).toEqual(['read']);
	});
});
