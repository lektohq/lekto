import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { phone } from '#lib/phone.svelte.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { left } from '#lib/testing/layers.ts';
import { choose, selectedValue } from '#lib/testing/select.ts';
import SearchSelect from './SearchSelect.svelte';
import { elapse, elapseUntil, fakeTime, settled } from '#lib/testing/time.ts';

const OPTIONS = [
	{ value: 'c1', label: 'Stadtwerke', keywords: 'SWM Energie' },
	{ value: 'c2', label: 'Nord Muster Versicherung' }
];

function field(props: Record<string, unknown> = {}) {
	const onchange = vi.fn();
	render(SearchSelect, {
		options: OPTIONS,
		title: 'Choose a contact',
		value: 'c2',
		placeholder: 'none yet',
		noneLabel: 'No contact',
		onchange,
		...props
	});
	return { onchange, trigger: screen.getByRole('combobox') };
}

afterEach(() => phone.override(null));

describe('SearchSelect', () => {
	it('opens as a sheet on a phone, named by its title, and closes on a choice', async () => {
		phone.override(true);
		const user = userEvent.setup();
		const { onchange, trigger } = field();
		expect(trigger.getAttribute('aria-haspopup')).toBe('dialog');
		await user.click(trigger);
		const sheet = await screen.findByRole('dialog', { name: 'Choose a contact' });
		await user.type(within(sheet).getByLabelText(m.assignment_search()), 'stadt');
		await user.click(within(sheet).getByRole('option', { name: 'Stadtwerke' }));
		expect(onchange).toHaveBeenLastCalledWith('c1');
		await left('dialog');
		expect(trigger.textContent).toContain('Stadtwerke');
	});

	it('links the search to its list, named as the picker and not "Suggestions..."', async () => {
		const user = userEvent.setup();
		const { trigger } = field();
		await user.click(trigger);
		const search = await screen.findByLabelText(m.assignment_search());
		// The list stands in a popover: read from the document.
		const list = document.querySelector('[role="listbox"]') as HTMLElement;
		expect(list.getAttribute('aria-label')).toBe('Choose a contact');
		expect(list.id).toBeTruthy();
		expect(search.getAttribute('aria-controls')).toBe(list.id);
	});

	it('finds an option by its words in any order, a word of its other names among them', async () => {
		phone.override(true);
		const user = userEvent.setup();
		const { trigger } = field();
		await user.click(trigger);
		const sheet = await screen.findByRole('dialog', { name: 'Choose a contact' });
		const search = within(sheet).getByLabelText(m.assignment_search());
		await user.type(search, 'Versicherung nord');
		expect(within(sheet).getByRole('option', { name: 'Nord Muster Versicherung' })).toBeTruthy();
		await user.clear(search);
		await user.type(search, 'energie stadt');
		expect(within(sheet).getByRole('option', { name: 'Stadtwerke' })).toBeTruthy();
		expect(within(sheet).queryByRole('option', { name: 'Nord Muster Versicherung' })).toBeNull();
	});

	it('finds an option by its second line too', async () => {
		phone.override(true);
		const user = userEvent.setup();
		const options = [
			{ value: 't1', label: 'Zahnarzt', hint: 'Gesundheit › Zahnarzt' },
			{ value: 't2', label: 'Miete', hint: 'Wohnung › Miete' }
		];
		const { trigger } = field({ options, value: '' });
		await user.click(trigger);
		const sheet = await screen.findByRole('dialog', { name: 'Choose a contact' });
		await user.type(within(sheet).getByLabelText(m.assignment_search()), 'wohnung');
		const found = within(sheet).getAllByRole('option');
		expect(found.map((option) => option.dataset.value)).toEqual(['t2']);
	});

	it('opens with an empty search again after it closed without a choice, the chosen one checked', async () => {
		const user = userEvent.setup();
		const { trigger } = field();
		await user.click(trigger);
		await user.type(await screen.findByLabelText(m.assignment_search()), 'stadt');
		await user.keyboard('{Escape}');
		await left('listbox');
		await user.click(trigger);
		const search = await screen.findByLabelText<HTMLInputElement>(m.assignment_search());
		expect(search.value).toBe('');
		const options = screen.getAllByRole('option', { hidden: true });
		expect(
			options.map((option) => [option.textContent?.trim(), option.querySelector('svg') !== null])
		).toEqual([
			['No contact', false],
			['Stadtwerke', false],
			['Nord Muster Versicherung', true]
		]);
	});

	it('is described by the error that makes it invalid', () => {
		const { trigger } = field({ 'aria-invalid': true, 'aria-describedby': 'contact-error' });
		expect(trigger.getAttribute('aria-invalid')).toBe('true');
		expect(trigger.getAttribute('aria-describedby')).toBe('contact-error');
	});

	it('shows the chosen one, finds one by what it is also called, and clears', async () => {
		const user = userEvent.setup();
		const { onchange, trigger } = field();
		expect(trigger.textContent).toContain('Nord Muster Versicherung');
		await fireEvent.click(trigger);
		await user.type(await screen.findByLabelText(m.assignment_search()), 'swm');
		// The popover counts as hidden here.
		const options = await screen.findAllByRole('option', { hidden: true });
		expect(options.map((option) => option.textContent?.trim())).toEqual(['Stadtwerke']);
		await user.click(options[0]);
		expect(onchange).toHaveBeenLastCalledWith('c1');
		expect(selectedValue(trigger)).toBe('c1');
		// The list it chose from leaves a frame later; opened again before, the old one is taken.
		await left('listbox');
		await choose(user, trigger, 'No contact');
		expect(onchange).toHaveBeenLastCalledWith('');
		expect(trigger.textContent).toContain('none yet');
	});

	it('says a value is set that the options do not hold, rather than none', () => {
		const { trigger } = field({ value: 'c9' });
		expect(trigger.textContent).toContain(m.rule_unknown());
		expect(trigger.textContent).not.toContain('none yet');
		expect(selectedValue(trigger)).toBe('c9');
	});

	it('opens without scrolling the page to the list before it is placed', async () => {
		fakeTime(); // the list is placed a frame or more later: a second passes at once
		const scroll = vi.spyOn(Element.prototype, 'scrollIntoView');
		const { trigger } = field();
		await fireEvent.click(trigger);
		await elapseUntil(() => screen.getByLabelText(m.assignment_search()));
		await elapse(1000);
		expect(scroll).not.toHaveBeenCalled();
		scroll.mockRestore();
	});

	it('makes what the search names after closing, once, and chooses it', async () => {
		const user = userEvent.setup();
		const create = vi.fn(async (name: string) => ({ value: 'c3', label: name }));
		const { onchange, trigger } = field({ create });
		await fireEvent.click(trigger);
		await user.type(await screen.findByLabelText(m.assignment_search()), 'Bäckerei Muster');
		const wanted = m.create_named({ name: 'Bäckerei Muster' });
		const offer = (await screen.findAllByRole('option', { hidden: true })).find(
			(option) => option.textContent?.trim() === wanted
		)!;
		await fireEvent.click(offer);
		await fireEvent.click(offer);
		await waitFor(() => expect(onchange).toHaveBeenLastCalledWith('c3'));
		expect(create).toHaveBeenCalledTimes(1);
		expect(create).toHaveBeenCalledWith('Bäckerei Muster');
		expect(trigger.textContent).toContain('Bäckerei Muster');
	});

	it('offers to make only a name no option has, however it is cased or spaced', async () => {
		const user = userEvent.setup();
		const { trigger } = field({ create: vi.fn() });
		await fireEvent.click(trigger);
		const search = await screen.findByLabelText(m.assignment_search());
		await user.type(search, ' stadtwerke ');
		expect(screen.queryByText(m.create_named({ name: 'stadtwerke' }))).toBeNull();
		await user.type(search, 'Süd');
		expect(screen.getByText(m.create_named({ name: 'stadtwerke Süd' }))).toBeTruthy();
	});

	it('does not open while it is disabled', async () => {
		const user = userEvent.setup();
		const { trigger } = field({ disabled: true });
		expect(isOff(trigger)).toBe(true);
		await user.click(trigger);
		await settled();
		expect(screen.queryByLabelText(m.assignment_search())).toBeNull();
	});

	it('keeps the value when what was to be made was not', async () => {
		const user = userEvent.setup();
		const create = vi.fn(async () => null);
		const { onchange, trigger } = field({ create });
		await fireEvent.click(trigger);
		await user.type(await screen.findByLabelText(m.assignment_search()), 'Bäckerei Muster');
		await user.click(await screen.findByText(m.create_named({ name: 'Bäckerei Muster' })));
		await waitFor(() => expect(create).toHaveBeenCalledOnce());
		expect(onchange).not.toHaveBeenCalled();
		expect(selectedValue(trigger)).toBe('c2');
	});
});
