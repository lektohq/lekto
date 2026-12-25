import { fireEvent, render, screen } from '@testing-library/svelte';
import { expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { isOff } from '#lib/testing/greyed.ts';
import ProposeDialog from './ProposeDialog.svelte';

it('starts with the name searched for, without blanks around it, and proposes no blank name', async () => {
	render(ProposeDialog, {
		open: true,
		kind: 'contact',
		name: ' Muster Netz ',
		document: 'doc-1',
		onproposed: vi.fn()
	});
	const name = await screen.findByRole('textbox', { name: m.field_name() });
	expect((name as HTMLInputElement).value).toBe('Muster Netz');
	const submit = screen.getByRole('button', { name: m.propose_submit() });
	expect(isOff(submit)).toBe(false);
	await fireEvent.input(name, { target: { value: '  ' } });
	expect(isOff(submit)).toBe(true);
});
