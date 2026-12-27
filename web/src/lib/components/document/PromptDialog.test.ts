import { render, screen, waitFor, within } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { describe, expect, it, vi } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { formatList } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import PromptDialog from './PromptDialog.svelte';

type Call = components['schemas']['ModelCallOut'];

const call = (system: string): Call =>
	({
		system,
		user: 'the text',
		images: [],
		answer: '{}',
		model: 'qwen3:8b',
		input_tokens: 12,
		output_tokens: 3,
		usage: { prompt_tokens: 12, completion_tokens: 3 }
	}) as unknown as Call;

describe('PromptDialog', () => {
	it('strikes through what Lekto discarded of an answer that corrected itself', async () => {
		const user = userEvent.setup();
		// Counted in code points: the emoji is one, as the API counts.
		const answer = '{"a": 1} 🙂 Wait — corrected: {"a": 2}';
		const start = Array.from(answer).length - 8;
		const corrected = {
			...call('the system'),
			answer,
			read: { start, end: start + 8 }
		} as unknown as Call;
		render(PromptDialog, { open: true, title: 'Prompt', meta: 'm', calls: [corrected] });
		await user.click(await screen.findByRole('button', { name: m.prompt_answer() }));
		const struck = [...document.querySelectorAll('del')].map((del) => del.textContent);
		expect(struck).toEqual([`${m.prompt_discarded()}: {"a": 1} 🙂 Wait — corrected: `]);
		const region = screen.getByRole('region', { name: m.prompt_answer() });
		expect(region.textContent).toContain('{"a": 2}');
		expect(region.querySelector('del')?.textContent).not.toContain('{"a": 2}');
		expect(screen.getByText(m.prompt_discarded_note())).toBeTruthy();
		// An answer read whole has nothing struck through.
		await user.click(screen.getByRole('button', { name: m.prompt_system() }));
		expect(document.querySelector('del')).toBeNull();
	});

	it('says in the dialog that a text could not be copied, until another one stands there', async () => {
		const user = userEvent.setup();
		const said = vi.spyOn(toast, 'success').mockImplementation(() => '');
		const write = vi.spyOn(navigator.clipboard, 'writeText');
		write.mockRejectedValueOnce(new DOMException('Denied.'));
		render(PromptDialog, { open: true, title: 'Prompt', meta: 'm', calls: [call('the system')] });
		const dialog = await screen.findByRole('dialog');
		const copy = screen.getByRole('button', { name: m.content_copy() });
		await user.click(copy);
		expect(await within(dialog).findByText(m.copy_failed())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.prompt_answer() }));
		expect(screen.queryByText(m.copy_failed())).toBeNull();
		await user.click(copy);
		await waitFor(() => expect(said).toHaveBeenCalledExactlyOnceWith(m.content_copied()));
		expect(await navigator.clipboard.readText()).toBe('{}');
	});

	it('starts another prompt at its first attempt', async () => {
		const user = userEvent.setup();
		const props = { open: true, title: 'Prompt · Judge', meta: 'qwen3:8b' };
		const { rerender } = render(PromptDialog, {
			...props,
			calls: [call('first of judge'), call('second of judge')]
		});
		await user.click(
			await screen.findByRole('button', { name: m.prompt_attempt({ number: 2, total: 2 }) })
		);
		expect(screen.getByText('second of judge')).toBeTruthy();
		// The same dialog shows the next prompt: its first attempt, not the second.
		await rerender({ ...props, calls: [call('first of reader'), call('second of reader')] });
		expect(screen.getByText('first of reader')).toBeTruthy();
		expect(screen.queryByText('second of reader')).toBeNull();
	});

	it('names the request for the facts apart from the attempts of the proposal', async () => {
		const user = userEvent.setup();
		const facts = { ...call('the system'), user: '', task: 'list the facts', request: 'facts' };
		render(PromptDialog, {
			open: true,
			title: 'Prompt · Language model',
			meta: 'm',
			calls: [call('the system'), call('the system'), facts as Call]
		});
		expect(
			await screen.findByRole('button', { name: m.prompt_attempt({ number: 2, total: 2 }) })
		).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.prompt_facts() }));
		await user.click(await screen.findByRole('button', { name: m.prompt_task() }));
		expect(screen.getByText('list the facts')).toBeTruthy();
	});

	it('names the requests for the fields of another type apart from the first', async () => {
		const later = { ...call('the system'), request: 'type' } as Call;
		const props = { open: true, title: 'Prompt · Fields', meta: 'm' };
		const { rerender } = render(PromptDialog, { ...props, calls: [call('the system'), later] });
		expect(await screen.findByRole('button', { name: m.prompt_type() })).toBeTruthy();
		await rerender({ ...props, calls: [call('the system'), later, { ...later }] });
		expect(screen.getByRole('button', { name: m.prompt_type_attempt({ number: 2 }) })).toBeTruthy();
	});

	it('shows what went to a webhook without a system message', async () => {
		render(PromptDialog, {
			open: true,
			title: 'Prompt · Recognise',
			meta: 'agent 1',
			calls: [call('')]
		});
		expect(await screen.findByText('the text')).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.prompt_system() })).toBeNull();
		expect(screen.getByRole('button', { name: m.prompt_answer() })).toBeTruthy();
	});

	it('shows the parts of a call in the order they were sent, with their tokens', async () => {
		const user = userEvent.setup();
		const sent = {
			system: 'S'.repeat(10),
			user: '',
			document: 'D'.repeat(60),
			task: 'T'.repeat(30),
			retry: null,
			images: [],
			answer: '{}',
			model: 'm',
			input_tokens: 100,
			output_tokens: 3,
			usage: { prompt_tokens: 100, completion_tokens: 3 }
		} as unknown as Call;
		const again = { ...sent, retry: 'not JSON' } as unknown as Call;
		render(PromptDialog, { open: true, title: 'Prompt', meta: 'm', calls: [sent, again] });

		const names = [m.prompt_system(), m.prompt_document(), m.prompt_task(), m.prompt_answer()];
		for (const name of names) expect(await screen.findByRole('button', { name })).toBeTruthy();
		expect(screen.queryByRole('button', { name: m.prompt_user() })).toBeNull();
		expect(screen.queryByRole('button', { name: m.prompt_retry() })).toBeNull();
		expect(screen.getByText(m.prompt_parts_note())).toBeTruthy();
		await user.click(screen.getByRole('button', { name: m.prompt_document() }));
		expect(screen.getByText(m.prompt_input({ characters: '60', tokens: '60' }))).toBeTruthy();

		await user.click(
			screen.getByRole('button', { name: m.prompt_attempt({ number: 2, total: 2 }) })
		);
		await user.click(await screen.findByRole('button', { name: m.prompt_retry() }));
		expect(screen.getByText('not JSON')).toBeTruthy();
	});

	it('names the page images that went after the text, and splits no tokens', async () => {
		const user = userEvent.setup();
		const sent = {
			system: 'S'.repeat(10),
			user: '',
			document: 'D'.repeat(60),
			task: 'T'.repeat(30),
			retry: null,
			images: [
				{ page: 1, width: 901, height: 1275 },
				{ page: 2, width: 901, height: 1275 }
			],
			answer: '{}',
			model: 'm',
			input_tokens: 3100,
			output_tokens: 3,
			usage: { prompt_tokens: 3100, completion_tokens: 3 }
		} as unknown as Call;
		render(PromptDialog, { open: true, title: 'Prompt', meta: 'm', calls: [sent] });
		await user.click(await screen.findByRole('button', { name: m.prompt_document() }));
		const page = (number: string) =>
			m.prompt_image({ page: number, width: '901', height: '1,275' });
		expect(
			screen.getByText(m.prompt_images({ pages: formatList([page('1'), page('2')]) }))
		).toBeTruthy();
		expect(screen.getByText(m.prompt_characters({ characters: '60' }))).toBeTruthy();
		// The images go with the document: the other parts name none.
		await user.click(screen.getByRole('button', { name: m.prompt_task() }));
		expect(screen.queryByText(/901/)).toBeNull();
	});
});
