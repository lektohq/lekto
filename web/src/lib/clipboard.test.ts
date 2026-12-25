import { userEvent } from '@testing-library/user-event';
import { toast } from 'svelte-sonner';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { copyText, writeClipboard } from '#lib/clipboard.ts';
import { m } from '#lib/paraglide/messages.js';

const said = () => ({
	done: vi.spyOn(toast, 'success').mockImplementation(() => ''),
	failed: vi.spyOn(toast, 'error').mockImplementation(() => '')
});

describe('copying a text', () => {
	// jsdom has no clipboard: this one is the test's.
	beforeEach(() => void userEvent.setup());
	afterEach(() => void vi.restoreAllMocks());

	it('puts it on the clipboard and says so', async () => {
		const { done, failed } = said();
		await copyText('12345');
		expect(await navigator.clipboard.readText()).toBe('12345');
		expect(done).toHaveBeenCalledExactlyOnceWith(m.content_copied());
		expect(failed).not.toHaveBeenCalled();
	});

	it('says that it failed where the browser refuses the clipboard', async () => {
		const { done, failed } = said();
		vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new DOMException('Denied.'));
		expect(await writeClipboard('12345')).toBe(false);
		await copyText('12345');
		expect(failed).toHaveBeenCalledExactlyOnceWith(m.copy_failed());
		expect(done).not.toHaveBeenCalled();
	});
});
