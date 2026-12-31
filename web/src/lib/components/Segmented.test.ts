import { render, screen, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import LayoutGrid from '@lucide/svelte/icons/layout-grid';
import List from '@lucide/svelte/icons/list';
import { describe, expect, it, vi } from 'vitest';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import Segmented from './Segmented.svelte';

const OPTIONS = [
	{ value: 'grid', label: 'Grid', icon: LayoutGrid },
	{ value: 'list', label: 'List', icon: List }
];

describe('Segmented', () => {
	it('presses the chosen one and reports a change once, not a click on the chosen one', async () => {
		const user = userEvent.setup();
		const onchange = vi.fn();
		render(Segmented, { label: 'Layout', value: 'grid', options: OPTIONS, onchange });
		const group = screen.getByRole('group', { name: 'Layout' });
		const grid = within(group).getByRole('button', { name: 'Grid' });
		const list = within(group).getByRole('button', { name: 'List' });
		expect([grid, list].map((button) => button.getAttribute('aria-pressed'))).toEqual([
			'true',
			'false'
		]);
		await user.click(grid);
		expect(onchange).not.toHaveBeenCalled();
		await user.click(list);
		expect(onchange).toHaveBeenCalledExactlyOnceWith('list');
		expect(list.getAttribute('aria-pressed')).toBe('true');
		expect(group.querySelector<HTMLElement>('[data-pill]')!.hidden).toBe(false);
	});

	it('holds an option that is not to be chosen now', async () => {
		const user = userEvent.setup();
		const onchange = vi.fn();
		render(Segmented, {
			label: 'Grouping',
			value: 'none',
			options: [
				{ value: 'none', label: 'None' },
				{ value: 'due', label: 'Deadline', disabled: true }
			],
			onchange
		});
		const due = screen.getByRole('button', { name: 'Deadline' });
		expect((due as HTMLButtonElement).disabled).toBe(true);
		await user.click(due);
		expect(onchange).not.toHaveBeenCalled();
	});

	it('says how much an option holds, also that it holds nothing', () => {
		render(Segmented, {
			label: 'Source',
			value: 'all',
			options: [
				{ value: 'all', label: 'All', count: 3 },
				{ value: 'learned', label: 'Learned', count: 0 },
				{ value: 'own', label: 'Own' }
			]
		});
		const said = screen.getAllByRole('button').map((button) => button.textContent);
		expect(said.map((text) => text?.replace(/\s+/g, ' ').trim())).toEqual([
			'All 3',
			'Learned 0',
			'Own'
		]);
	});

	it('says on hover what more there is to say of an option', async () => {
		render(Segmented, {
			label: 'Grouping',
			value: 'none',
			options: [
				{ value: 'none', label: 'None' },
				{ value: 'due', label: 'Deadline', hint: 'By the day something is due' }
			]
		});
		const due = screen.getByRole('button', { name: 'Deadline' });
		expect(await tooltipOf(userEvent.setup(), due)).toBe('By the day something is due');
	});

	it('names icons only by their label, read out and on hover', async () => {
		render(Segmented, { label: 'Layout', value: 'list', options: OPTIONS, names: 'hidden' });
		const list = screen.getByRole('button', { name: 'List' });
		// On hover a tooltip says it (web/DESIGN.md: no native title on a button).
		expect(list.hasAttribute('title')).toBe(false);
		expect(list.textContent?.trim()).toBe('');
		expect(await tooltipOf(userEvent.setup(), list)).toBe('List');
	});

	it('is as wide as a finger on a phone, with its icon alone too', () => {
		const { unmount } = render(Segmented, {
			label: 'Layout',
			value: 'list',
			options: OPTIONS,
			names: 'hidden',
			size: 'sm'
		});
		const small = screen.getByRole('button', { name: 'List' }).className.split(' ');
		expect(small).toEqual(expect.arrayContaining(['max-sm:w-11', 'max-sm:min-w-11']));
		expect(small).not.toContain('max-sm:w-10');
		unmount();
		// Where a narrow place hides the names, the width is not set: the least is.
		render(Segmented, { label: 'Layout', value: 'list', options: OPTIONS, names: '@xl' });
		expect(screen.getByRole('button', { name: 'List' }).className).toContain('max-sm:min-w-11');
	});
});
