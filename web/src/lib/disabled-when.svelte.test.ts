// What is disabled while the focus is on it keeps the focus (web/DESIGN.md, "Focus"): the same for every
// control of the app.
import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet, type Component } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import SearchSelect from '#lib/components/SearchSelect.svelte';
import Select from '#lib/components/Select.svelte';
import SelectionChooser from '#lib/components/SelectionChooser.svelte';
import { Button } from '#lib/components/ui/button/index.ts';
import { Switch } from '#lib/components/ui/switch/index.ts';
import { readyForFocus } from '#lib/disabled-when.ts';
import { phone } from '#lib/phone.svelte.ts';
import { settled } from '#lib/testing/time.ts';

const children = createRawSnippet(() => ({ render: () => '<span>Apply</span>' }));
const options = [
	{ value: 'a', label: 'Alpha' },
	{ value: 'b', label: 'Beta' }
];
const acted = vi.fn();

/** Every control that can be disabled: how it is drawn, and what it says once it acted. */
const CONTROLS: [string, Component<Record<string, unknown>>, Record<string, unknown>, string][] = [
	[
		'a button',
		Button as Component<Record<string, unknown>>,
		{ children, onclick: acted },
		'button'
	],
	[
		'a switch',
		Switch as Component<Record<string, unknown>>,
		{ 'aria-label': 'On', onCheckedChange: acted },
		'switch'
	],
	[
		'a select',
		Select as unknown as Component<Record<string, unknown>>,
		{ options, value: 'a', 'aria-label': 'Pick', onchange: acted },
		'combobox'
	],
	[
		'a select with a search',
		SearchSelect as unknown as Component<Record<string, unknown>>,
		{ options, value: 'a', 'aria-label': 'Pick', placeholder: '', onchange: acted },
		'combobox'
	],
	[
		'the button of a menu',
		SelectionChooser as unknown as Component<Record<string, unknown>>,
		{ children, onpage: acted, onnone: acted },
		'button'
	]
];

afterEach(() => {
	acted.mockReset();
	phone.override(null);
});

/** Whether nothing opened over the page. */
const nothingOpen = () =>
	document.querySelector('[role="listbox"], [role="menu"], [role="dialog"]') === null;

describe('a control that is disabled while the focus is on it', () => {
	it.each(CONTROLS)('%s keeps it, and does nothing', async (_name, component, rest, role) => {
		const user = userEvent.setup();
		const props = $state({ ...rest, disabled: false });
		render(component, props);
		const control = screen.getByRole(role) as HTMLButtonElement;
		control.focus();

		props.disabled = true;
		await settled();
		expect(document.activeElement).toBe(control);
		expect(control.disabled).toBe(false);
		expect(control.getAttribute('aria-disabled')).toBe('true');
		await user.click(control);
		await user.keyboard('{Enter} {ArrowDown}b');
		await settled();
		expect(acted).not.toHaveBeenCalled();
		expect(nothingOpen()).toBe(true);

		// The focus goes on: from there on it is disabled as any other.
		await user.tab();
		expect(document.activeElement).not.toBe(control);
		expect(control.disabled).toBe(true);
		expect(control.hasAttribute('aria-disabled')).toBe(false);

		props.disabled = false;
		await settled();
		expect(control.disabled).toBe(false);
		await user.click(control);
		await settled();
		expect(acted.mock.calls.length > 0 || !nothingOpen()).toBe(true);
	});

	it.each([
		['a button', { 'aria-label': 'Other' }],
		['a switch', { checked: true }],
		['a select', { value: 'b' }],
		['a select with a search', { value: 'b' }]
	])('%s stays disabled while something else about it changes', async (name, other) => {
		const [, component, rest, role] = CONTROLS.find(([control]) => control === name)!;
		const props = $state<Record<string, unknown>>({ ...rest, disabled: true });
		render(component, props);
		const control = screen.getByRole(role) as HTMLButtonElement;
		const before = control.outerHTML;
		Object.assign(props, other);
		await settled();
		expect(control.outerHTML).not.toBe(before);
		expect(control.disabled).toBe(true);

		// Held with the focus, it stays held as well.
		readyForFocus(control);
		control.focus();
		Object.assign(props, rest, { checked: false, 'aria-label': 'Pick' });
		await settled();
		expect(control.disabled).toBe(false);
		expect(control.getAttribute('aria-disabled')).toBe('true');
	});

	it('is free again where the reason went before the focus did', async () => {
		const props = $state({ children, onclick: acted, disabled: false });
		render(Button, props);
		const button = screen.getByRole('button') as HTMLButtonElement;
		button.focus();
		props.disabled = true;
		await settled();
		props.disabled = false;
		await settled();
		expect(button.hasAttribute('aria-disabled')).toBe(false);
		await userEvent.keyboard('{Enter}');
		expect(acted).toHaveBeenCalledTimes(1);
	});

	it('stays held while the window is left with the focus on it', async () => {
		const props = $state({ children, disabled: false });
		render(Button, props);
		const button = screen.getByRole('button') as HTMLButtonElement;
		button.focus();
		props.disabled = true;
		await settled();
		// The window's blur reaches the element, which stays the active one.
		button.dispatchEvent(new FocusEvent('blur'));
		expect(button.disabled).toBe(false);
		expect(document.activeElement).toBe(button);
	});

	it('is held as well once a dialog it opened gives the focus back', async () => {
		const props = $state({ children, onclick: acted, disabled: false });
		render(Button, props);
		const button = screen.getByRole('button') as HTMLButtonElement;
		/** Open a dialog from the button; what is disabled (or not) by its steps, then it closes. */
		const opened = async (...steps: boolean[]) => {
			button.focus();
			document.body.insertAdjacentHTML('beforeend', '<p role="dialog"><a href="#s">Save</a></p>');
			screen.getByRole('link').focus();
			for (const disabled of steps) {
				props.disabled = disabled;
				await settled();
				expect(button.disabled).toBe(disabled);
			}
			screen.getByRole('dialog').remove();
			await settled();
			expect(document.activeElement).toBe(button);
		};
		await opened(true);
		expect(button.getAttribute('aria-disabled')).toBe('true');
		await userEvent.keyboard('{Enter}');
		expect(acted).not.toHaveBeenCalled();
		await userEvent.tab();
		expect(button.disabled).toBe(true);

		// Free again by then, it is held no more.
		props.disabled = false;
		await settled();
		await opened(true, false);
		expect(button.hasAttribute('aria-disabled')).toBe(false);
		await userEvent.keyboard('{Enter}');
		expect(acted).toHaveBeenCalledTimes(1);
	});

	it('is disabled at once where the focus is elsewhere', async () => {
		const props = $state({ children, disabled: false });
		render(Button, props);
		props.disabled = true;
		await settled();
		expect((screen.getByRole('button') as HTMLButtonElement).disabled).toBe(true);
	});

	it('is a link without an address, which keeps the focus as well', async () => {
		const props = $state({ children, href: '/next', onclick: acted, disabled: false });
		render(Button, props);
		const link = screen.getByRole('link');
		link.focus();
		props.disabled = true;
		await settled();
		expect(link.isConnected).toBe(true);
		expect(link.hasAttribute('href')).toBe(false);
		// Focusable, and no stop of Tab.
		expect(link.getAttribute('tabindex')).toBe('-1');
		await userEvent.click(link);
		expect(acted).not.toHaveBeenCalled();
	});

	it('is the system’s select of a phone, which opens nothing and changes nothing', async () => {
		phone.override(true);
		const props = $state({ options, value: 'a', 'aria-label': 'Pick', disabled: false });
		render(Select, props);
		const field = screen.getByRole('combobox') as HTMLSelectElement;
		expect(field.tagName).toBe('SELECT');
		field.focus();
		props.disabled = true;
		await settled();
		expect(document.activeElement).toBe(field);
		expect(field.getAttribute('aria-disabled')).toBe('true');
		for (const event of [
			new MouseEvent('mousedown', { cancelable: true, bubbles: true }),
			new KeyboardEvent('keydown', { key: 'ArrowDown', cancelable: true, bubbles: true })
		])
			expect(field.dispatchEvent(event), event.type).toBe(false);
		// The way on stays open.
		const tab = new KeyboardEvent('keydown', { key: 'Tab', cancelable: true, bubbles: true });
		expect(field.dispatchEvent(tab)).toBe(true);
	});
});
