import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import { personOnlyKinds } from '#lib/identifiers.ts';
import { m } from '#lib/paraglide/messages.js';
import { optionsOf } from '#lib/testing/select.ts';
import FactAdd from './FactAdd.svelte';

it('offers the kinds that are a person’s alone to admins only', async () => {
	const offered = async (admin: boolean) => {
		const view = render(FactAdd, { admin, ondecide: vi.fn(), oncancel: vi.fn() });
		const kinds = await optionsOf(
			screen.getByLabelText(m.facts_add_kind(), { selector: 'button' })
		);
		view.unmount();
		return kinds.filter(({ value }) => (personOnlyKinds() as string[]).includes(value)).length;
	};
	expect(await offered(false)).toBe(0);
	expect(await offered(true)).toBe(personOnlyKinds().length);
	expect(personOnlyKinds()).not.toEqual([]);
});

it('adds the value without the blanks around it, and no blank one', async () => {
	const ondecide = vi.fn();
	render(FactAdd, { admin: false, ondecide, oncancel: vi.fn() });
	const value = screen.getByRole('textbox', { name: m.facts_decide_value() });
	await userEvent.type(value, '  {Enter}');
	expect(ondecide).not.toHaveBeenCalled();
	await userEvent.type(value, '4711 {Enter}');
	expect(ondecide).toHaveBeenCalledExactlyOnceWith({
		action: 'add',
		kind: 'invoice_number',
		value: '4711'
	});
});
