import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import PasswordDialog from './PasswordDialog.svelte';

const PROPS = { title: 'Muster ID', description: 'Your password first.', submitLabel: 'Link' };

// The password before a step that needs it (a second factor, single sign-on): it goes once the
// dialog closes, whichever way, and does not wait in memory for the next time (WR-08). The field
// is read as the closing dialog leaves it, not only when it opens again (NB-03).
describe('PasswordDialog', () => {
	it('hands the password to the step and forgets it once it closes', async () => {
		const user = userEvent.setup();
		const onsubmit = vi.fn(async () => {});
		const { rerender } = render(PasswordDialog, { ...PROPS, open: true, onsubmit });
		const dialog = await screen.findByRole('dialog', { name: 'Muster ID' });
		const field = within(dialog).getByLabelText(m.password_current()) as HTMLInputElement;
		const submit = within(dialog).getByRole('button', { name: 'Link' });
		expect((submit as HTMLButtonElement).disabled).toBe(true);
		await user.type(field, 'correct horse');
		await user.click(submit);
		expect(onsubmit).toHaveBeenCalledWith('correct horse');
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(field.value).toBe('');

		await rerender({ open: true });
		const again = await screen.findByRole('dialog', { name: 'Muster ID' });
		expect((within(again).getByLabelText(m.password_current()) as HTMLInputElement).value).toBe('');
	});

	it('forgets it on "Abbrechen" too', async () => {
		const user = userEvent.setup();
		const onsubmit = vi.fn(async () => {});
		const { rerender } = render(PasswordDialog, { ...PROPS, open: true, onsubmit });
		const dialog = await screen.findByRole('dialog', { name: 'Muster ID' });
		const field = within(dialog).getByLabelText(m.password_current()) as HTMLInputElement;
		await user.type(field, 'correct horse');
		await user.click(within(dialog).getByRole('button', { name: m.cancel() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(field.value).toBe('');

		await rerender({ open: true });
		const again = await screen.findByRole('dialog', { name: 'Muster ID' });
		expect((within(again).getByLabelText(m.password_current()) as HTMLInputElement).value).toBe('');
		expect(onsubmit).not.toHaveBeenCalled();
	});
});
