import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import ProcessingRuns from './ProcessingRuns.svelte';

it('offers to process again only to who may', async () => {
	const onreprocess = vi.fn();
	const props = {
		runs: [1],
		shown: 1,
		glanceOf: () => ({ status: 'completed' as const, started: null, finished: null }),
		tokens: null,
		onchoose: vi.fn(),
		onreprocess
	};
	const { rerender } = render(ProcessingRuns, { ...props, canReprocess: false });
	expect(screen.queryByRole('button')).toBeNull();
	await rerender({ canReprocess: true });
	await userEvent.click(screen.getByRole('button', { name: m.reprocess_title() }));
	expect(onreprocess).toHaveBeenCalledOnce();
});
