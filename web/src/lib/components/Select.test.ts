import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { phone } from '#lib/phone.svelte.ts';
import { choose, optionsOf, selectedValue } from '#lib/testing/select.ts';
import Select from './Select.svelte';

const OPTIONS = [
	{ value: '', label: 'None' },
	{ value: 'a', label: 'Alpha' },
	{ value: 'b', label: 'Beta' }
];

afterEach(() => phone.override(null));

describe('Select', () => {
	it('is a list wider than a phone: its value shows, a choice is reported', async () => {
		const onchange = vi.fn();
		render(Select, { options: OPTIONS, value: 'a', 'aria-label': 'Pick', onchange });
		const field = screen.getByRole('combobox', { name: 'Pick' });
		expect(field.tagName).toBe('BUTTON');
		expect(field.textContent).toContain('Alpha');
		expect((await optionsOf(field)).map((option) => option.label)).toEqual([
			'None',
			'Alpha',
			'Beta'
		]);
		await choose(userEvent.setup(), field, 'b');
		expect(onchange).toHaveBeenCalledWith('b');
		expect(selectedValue(field)).toBe('b');
		expect(field.textContent).toContain('Beta');
	});

	it('controls its list, which carries the field’s name', async () => {
		const user = userEvent.setup();
		render(Select, { options: OPTIONS, value: 'a', 'aria-label': 'Pick' });
		const field = screen.getByRole('combobox', { name: 'Pick' });
		const controls = field.getAttribute('aria-controls');
		expect(controls).toBeTruthy();
		await user.click(field);
		// The list stands in a popover: read from the document.
		const list = await waitFor(() => {
			const found = document.querySelector('[role="listbox"]');
			expect(found).not.toBeNull();
			return found as HTMLElement;
		});
		expect(list.id).toBe(controls);
		expect(list.getAttribute('aria-label')).toBe('Pick');
		// The one chosen has a check, and no other.
		const checked = [...list.querySelectorAll('[role="option"]:has(svg)')];
		expect(checked.map((option) => option.textContent?.trim())).toEqual(['Alpha']);
	});

	it('names its list after the field where a visible label names the field', async () => {
		const user = userEvent.setup();
		render(Select, { options: OPTIONS, value: 'a', id: 'kind' });
		const field = screen.getByRole('combobox');
		await user.click(field);
		const list = await waitFor(() => {
			const found = document.querySelector('[role="listbox"]');
			expect(found).not.toBeNull();
			return found as HTMLElement;
		});
		expect(list.getAttribute('aria-labelledby')).toBe('kind');
		expect(list.hasAttribute('aria-label')).toBe(false);
		expect(field.getAttribute('aria-controls')).toBe(list.id);
	});

	it('is the system’s own on a phone', async () => {
		phone.override(true);
		const onchange = vi.fn();
		render(Select, { options: OPTIONS, value: '', 'aria-label': 'Pick', onchange });
		const field = screen.getByRole('combobox', { name: 'Pick' });
		expect(field.tagName).toBe('SELECT');
		await choose(userEvent.setup(), field, 'a');
		expect(onchange).toHaveBeenCalledWith('a');
	});

	it('stands at the value kept on a phone where a choice is refused, ready for it again', async () => {
		phone.override(true);
		const user = userEvent.setup();
		const asked: string[] = [];
		// As a caller that saves a choice at once and was refused.
		render(Select, {
			options: OPTIONS,
			'aria-label': 'Pick',
			get value() {
				return 'a';
			},
			set value(next) {
				asked.push(next);
			}
		});
		const field = screen.getByRole('combobox', { name: 'Pick' });
		await choose(user, field, 'b');
		await waitFor(() => expect(selectedValue(field)).toBe('a'));
		await choose(user, field, 'b');
		expect(asked).toEqual(['b', 'b']);
	});

	const GROUPED = [...OPTIONS, { value: 'c', label: 'Gamma', group: 'Greek' }];

	it('heads a group of options with its name', async () => {
		const user = userEvent.setup();
		render(Select, { options: GROUPED, value: 'a', 'aria-label': 'Pick' });
		await user.click(screen.getByRole('combobox', { name: 'Pick' }));
		// The list stands in a popover: read from the document.
		const group = await waitFor(() => {
			const found = document.querySelector('[role="listbox"] [role="group"]');
			expect(found).not.toBeNull();
			return found as HTMLElement;
		});
		expect(group.textContent).toContain('Greek');
		expect(group.textContent).toContain('Gamma');
		expect(group.textContent).not.toContain('Beta');
	});

	it('groups the system’s own options on a phone', () => {
		phone.override(true);
		render(Select, { options: GROUPED, value: 'a', 'aria-label': 'Pick' });
		const groups = screen.getByRole('combobox', { name: 'Pick' }).querySelectorAll('optgroup');
		expect([...groups].map((group) => group.label)).toEqual(['Greek']);
		expect(groups[0].textContent).toBe('Gamma');
	});
});
