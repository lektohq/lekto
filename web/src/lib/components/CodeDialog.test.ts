import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import CodeDialog from './CodeDialog.svelte';

const PROPS = { title: 'Turn on', description: 'The code from the app.', submitLabel: 'Turn on' };

// A code of the second factor goes once its dialog closes, whichever way, as the password of
// PasswordDialog does (NB-03). The field is read as the closing dialog leaves it: one that
// cleared the code only when it opened again would keep it until then, which the reopened field
// alone does not show.
describe('CodeDialog', () => {
	it('hands the code to the step without spaces and forgets it as it closes', async () => {
		const user = userEvent.setup();
		const onsubmit = vi.fn(async () => {});
		const { rerender } = render(CodeDialog, { ...PROPS, open: true, onsubmit });
		const dialog = await screen.findByRole('dialog', { name: 'Turn on' });
		const field = within(dialog).getByLabelText(m.totp_code()) as HTMLInputElement;
		const submit = within(dialog).getByRole('button', { name: 'Turn on' });
		expect((submit as HTMLButtonElement).disabled).toBe(true);
		await user.type(field, '12 345');
		await user.click(submit);
		expect(onsubmit).toHaveBeenCalledWith('12345');
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(field.value).toBe('');

		await rerender({ open: true });
		const again = await screen.findByRole('dialog', { name: 'Turn on' });
		expect((within(again).getByLabelText(m.totp_code()) as HTMLInputElement).value).toBe('');
	});

	it('forgets it on "Abbrechen" too', async () => {
		const user = userEvent.setup();
		const onsubmit = vi.fn(async () => {});
		render(CodeDialog, { ...PROPS, open: true, onsubmit });
		const dialog = await screen.findByRole('dialog', { name: 'Turn on' });
		const field = within(dialog).getByLabelText(m.totp_code()) as HTMLInputElement;
		await user.type(field, '12345');
		await user.click(within(dialog).getByRole('button', { name: m.cancel() }));
		await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
		expect(field.value).toBe('');
		expect(onsubmit).not.toHaveBeenCalled();
	});

	it('keeps the code while the API refuses it, to be corrected', async () => {
		const user = userEvent.setup();
		const onsubmit = vi.fn(async () => {
			throw new Error('the code is wrong');
		});
		render(CodeDialog, { ...PROPS, open: true, onsubmit });
		const dialog = await screen.findByRole('dialog', { name: 'Turn on' });
		const field = within(dialog).getByLabelText(m.totp_code()) as HTMLInputElement;
		await user.type(field, '12345');
		await user.click(within(dialog).getByRole('button', { name: 'Turn on' }));
		await waitFor(() => expect(dialog.textContent).toContain(m.error_unexpected({ status: 0 })));
		expect(field.value).toBe('12345');
	});
});

// The field of each dialog is its own and names the API's answer, as in PasswordDialog
// (web/DESIGN.md, "Fields": errors tied to their field); TotpCard holds three of them (NB-03).
describe('the field of CodeDialog', () => {
	it('names the answer of the API under it as its description', async () => {
		const user = userEvent.setup();
		const onsubmit = vi.fn(async () => {
			throw new Error('the code is wrong');
		});
		render(CodeDialog, { ...PROPS, open: true, onsubmit });
		const dialog = await screen.findByRole('dialog', { name: 'Turn on' });
		const field = within(dialog).getByLabelText(m.totp_code());
		expect(field.getAttribute('aria-describedby')).toBeNull();
		await user.type(field, '12345');
		await user.click(within(dialog).getByRole('button', { name: 'Turn on' }));
		const error = m.error_unexpected({ status: 0 });
		await waitFor(() => expect(dialog.textContent).toContain(error));
		const described = field.getAttribute('aria-describedby');
		expect(described).toBeTruthy();
		expect(document.getElementById(described!)?.textContent).toContain(error);
	});

	it('has an id of its own in each dialog', async () => {
		const onsubmit = vi.fn(async () => {});
		render(CodeDialog, { ...PROPS, title: 'Turn on', open: true, onsubmit });
		render(CodeDialog, { ...PROPS, title: 'Turn off', open: true, onsubmit });
		const fields = await Promise.all(
			['Turn on', 'Turn off'].map(async (name) =>
				within(await screen.findByRole('dialog', { name, hidden: true })).getByLabelText(
					m.totp_code()
				)
			)
		);
		expect(fields[0]).not.toBe(fields[1]);
		expect(fields[0].id).not.toBe(fields[1].id);
	});
});
