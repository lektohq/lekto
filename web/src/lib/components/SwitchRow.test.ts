import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import SwitchRow from './SwitchRow.svelte';

const description = (element: HTMLElement) =>
	(element.getAttribute('aria-describedby') ?? '')
		.split(' ')
		.map((id) => document.getElementById(id)?.textContent?.trim());

describe('SwitchRow', () => {
	it('names the switch by its label and describes it by its line and its help', async () => {
		render(SwitchRow, { label: 'Nur von Hand', line: 'Eine Zeile.', hint: 'Die Hilfe.' });
		const knob = screen.getByRole('switch', { name: 'Nur von Hand' });
		expect(description(knob)).toEqual(['Eine Zeile.', 'Die Hilfe.']);
		expect(knob.getAttribute('aria-checked')).toBe('false');
		await userEvent.click(knob);
		expect(knob.getAttribute('aria-checked')).toBe('true');
	});

	it('describes it by its line alone without help, and may be off limits', async () => {
		render(SwitchRow, { label: 'Alle', line: 'Eine Zeile.', checked: true, disabled: true });
		const knob = screen.getByRole('switch', { name: 'Alle' });
		expect(description(knob)).toEqual(['Eine Zeile.']);
		expect((knob as HTMLButtonElement).disabled).toBe(true);
		await userEvent.click(knob);
		expect(knob.getAttribute('aria-checked')).toBe('true');
	});
});
