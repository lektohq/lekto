import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { settled } from '#lib/testing/time.ts';
import ConfirmDialog from './ConfirmDialog.svelte';

/** An action that answers when the test says so. */
function held() {
	let end: { answer: () => void; refuse: (error: Error) => void } = {
		answer: () => {},
		refuse: () => {}
	};
	const run = vi.fn(() => new Promise<void>((answer, refuse) => void (end = { answer, refuse })));
	return { run, answer: () => end.answer(), refuse: () => end.refuse(new Error('refused')) };
}

function ask(onconfirm: () => Promise<void>, title = 'Delete “A”?') {
	const props = $state({
		open: true,
		title,
		description: 'It is gone for good.',
		confirmLabel: 'Delete',
		onconfirm
	});
	render(ConfirmDialog, props);
	return props;
}

const button = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement;
const question = () => screen.queryByRole('alertdialog');

afterEach(() => vi.restoreAllMocks());

describe('ConfirmDialog', () => {
	it('closes once its action is done', async () => {
		const action = held();
		ask(action.run);
		await userEvent.click(button('Delete'));
		expect(question()).not.toBeNull();
		action.answer();
		await vi.waitFor(() => expect(question()).toBeNull());
	});

	it('stays where the action fails, with the reason, and can be confirmed again', async () => {
		const error = vi.spyOn(toast, 'error');
		const action = held();
		ask(action.run);
		await userEvent.click(button('Delete'));
		action.refuse();
		await vi.waitFor(() => expect(error).toHaveBeenCalled());
		expect(question()).not.toBeNull();
		await userEvent.click(button('Delete'));
		expect(action.run).toHaveBeenCalledTimes(2);
	});

	it('is closed by nothing while its action runs, and keeps the focus', async () => {
		const action = held();
		ask(action.run);
		await userEvent.click(button('Delete'));
		expect(document.activeElement).toBe(button('Delete'));
		for (const name of ['Delete', m.cancel()]) {
			expect(button(name).getAttribute('aria-disabled'), name).toBe('true');
			expect(button(name).disabled, name).toBe(false);
		}
		await userEvent.keyboard('{Escape}');
		await userEvent.click(button(m.cancel()));
		await userEvent.click(button('Delete'));
		await userEvent.keyboard('{Enter}');
		await settled();
		expect(question()).not.toBeNull();
		expect(action.run).toHaveBeenCalledTimes(1);
	});

	it('is left open by the answer to the question before it', async () => {
		const first = held();
		const props = ask(first.run);
		await userEvent.click(button('Delete'));
		// The place that asks closes it (the page under it changed) and asks something else.
		props.open = false;
		await vi.waitFor(() => expect(question()).toBeNull());
		const second = held();
		[props.title, props.onconfirm, props.open] = ['Delete “B”?', second.run, true];
		await screen.findByRole('alertdialog', { name: 'Delete “B”?' });
		expect(button('Delete').hasAttribute('aria-disabled')).toBe(false);
		first.answer();
		await settled();
		expect(question()?.textContent).toContain('Delete “B”?');
	});
});
