import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { left } from '#lib/testing/layers.ts';
import { arrive, leave } from '#lib/testing/leaving.ts';
import { elapse, elapseUntil, fakeTime } from '#lib/testing/time.ts';
import SecretDialog from './SecretDialog.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

describe('SecretDialog', () => {
	it('says a secret was copied until another one is shown', async () => {
		const user = userEvent.setup();
		const writeText = vi.fn(async () => {});
		vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
		const { rerender } = render(SecretDialog, {
			secret: 'first',
			title: 'Token',
			description: 'Once',
			onclose: () => {}
		});
		await user.click(await screen.findByRole('button', { name: m.secret_copy() }));
		expect(writeText).toHaveBeenCalledWith('first');
		expect(screen.getByRole('button', { name: m.secret_copied() })).toBeTruthy();
		await rerender({ secret: 'second' });
		expect(screen.getByRole('button', { name: m.secret_copy() })).toBeTruthy();
	});

	it('closes on "Ist gesichert"', async () => {
		const user = userEvent.setup();
		const [onclose, ondone] = [vi.fn(), vi.fn()];
		render(SecretDialog, { secret: 'once', title: 'Token', description: '', onclose, ondone });
		await user.click(await screen.findByRole('button', { name: m.secret_done() }));
		expect(onclose).toHaveBeenCalledTimes(1);
		expect(ondone).toHaveBeenCalledTimes(1);
	});

	it('stays as it is after a click beside it, not even asking', async () => {
		fakeTime();
		const onclose = vi.fn();
		render(SecretDialog, { secret: 'once', title: 'Token', description: '', onclose });
		const dialog = await elapseUntil(() => screen.getByRole('dialog', { name: 'Token' }));
		const beside = document.querySelector('[data-slot="dialog-overlay"]')!;
		await fireEvent.pointerDown(beside, {
			button: 0,
			pointerType: 'mouse',
			clientX: 5,
			clientY: 5
		});
		await elapse(1000);
		expect(dialog.isConnected).toBe(true);
		expect(screen.queryByRole('alertdialog')).toBeNull();
		expect(onclose).not.toHaveBeenCalled();
	});

	it('gives the focus where it is told as it closes', async () => {
		const row = document.createElement('button');
		document.body.append(row);
		const { rerender } = render(SecretDialog, {
			secret: 'once',
			title: 'Token',
			description: '',
			onclose: vi.fn(),
			returnTo: row
		});
		const dialog = await screen.findByRole('dialog', { name: 'Token' });
		await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
		await rerender({ secret: null });
		await left('dialog');
		await waitFor(() => expect(document.activeElement).toBe(row));
		row.remove();
	});

	const question = () => screen.findByRole('alertdialog', { name: m.secret_unsaved_title() });

	it('asks on Escape whether it is stored, and closes unasked once it was copied', async () => {
		const user = userEvent.setup();
		vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: async () => {} } });
		const onclose = vi.fn();
		render(SecretDialog, { secret: 'only-once', title: 'Token', description: 'Once', onclose });
		await screen.findByRole('dialog', { name: 'Token' });
		await user.keyboard('{Escape}');
		await user.click(within(await question()).getByRole('button', { name: m.cancel() }));
		await left('alertdialog');
		expect(onclose).not.toHaveBeenCalled();

		await user.click(screen.getByRole('button', { name: m.secret_copy() }));
		await user.keyboard('{Escape}');
		await waitFor(() => expect(onclose).toHaveBeenCalledOnce());
		expect(screen.queryByRole('alertdialog')).toBeNull();
	});

	it('knows a secret beside others as copied, too', async () => {
		const user = userEvent.setup();
		vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: async () => {} } });
		const onclose = vi.fn();
		const field = { label: 'API token' };
		render(SecretDialog, { secret: 'once', title: 'iPhone', description: '', field, onclose });
		await user.click(
			await screen.findByRole('button', { name: m.apple_shortcut_copy({ what: field.label }) })
		);
		await user.keyboard('{Escape}');
		await waitFor(() => expect(onclose).toHaveBeenCalledOnce());
		expect(screen.queryByRole('alertdialog')).toBeNull();
	});

	it('says that it could not be copied, and asks before closing, until it was', async () => {
		const user = userEvent.setup();
		const writeText = vi.fn(async () => {});
		writeText.mockRejectedValueOnce(new Error('denied'));
		vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
		render(SecretDialog, { secret: 'once', title: 'Token', description: '', onclose: vi.fn() });
		await user.click(await screen.findByRole('button', { name: m.secret_copy() }));
		expect((await screen.findByRole('alert')).textContent?.trim()).toBe(m.copy_failed());
		expect(screen.queryByRole('button', { name: m.secret_copied() })).toBeNull();
		await user.keyboard('{Escape}');
		await user.click(within(await question()).getByRole('button', { name: m.cancel() }));
		await left('alertdialog');

		await user.click(screen.getByRole('button', { name: m.secret_copy() }));
		expect(await screen.findByRole('button', { name: m.secret_copied() })).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('says under a value beside others that there is no clipboard, until another stands there', async () => {
		const user = userEvent.setup();
		// As on a page without HTTPS.
		vi.stubGlobal('navigator', { ...navigator, clipboard: undefined });
		const field = { label: 'API token' };
		const { rerender } = render(SecretDialog, {
			secret: 'first',
			title: 'iPhone',
			description: '',
			field,
			onclose: vi.fn()
		});
		await user.click(
			await screen.findByRole('button', { name: m.apple_shortcut_copy({ what: field.label }) })
		);
		expect((await screen.findByRole('alert')).textContent?.trim()).toBe(m.copy_failed());
		await rerender({ secret: 'second' });
		expect(screen.getByText('second')).toBeTruthy();
		expect(screen.queryByRole('alert')).toBeNull();
	});

	it('asks before the page is left with it, and what comes next stays away then', async () => {
		const [onclose, ondone] = [vi.fn(), vi.fn()];
		render(SecretDialog, { secret: 'once', title: 'Token', description: '', onclose, ondone });
		await screen.findByRole('dialog', { name: 'Token' });
		const list = new URL('http://lekto/ui/webhooks');
		expect(leave(list)).toBe(true);
		const stored = within(await question()).getByRole('button', { name: m.secret_done() });
		expect(onclose).not.toHaveBeenCalled();
		vi.mocked(goto).mockImplementationOnce(async () => {
			expect(leave(list)).toBe(false);
			arrive();
		});
		await fireEvent.click(stored);
		await waitFor(() => expect(onclose).toHaveBeenCalledOnce());
		expect(ondone).not.toHaveBeenCalled();
	});
});
