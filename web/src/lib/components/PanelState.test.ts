import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import PanelState from './PanelState.svelte';

const NOTHING = 'Noch keine Tags.';
const READ = 'Haushalt';

/** The panel's words from top to bottom, in the given state. */
function shown(state: { problem?: string; loading?: boolean; empty?: string }) {
	const { container } = render(PanelState, {
		problem: null,
		loading: false,
		onretry: vi.fn(),
		children: createRawSnippet(() => ({ render: () => `<p>${READ}</p>` })),
		...state
	});
	return [...container.querySelectorAll('p, [role="status"]')].map((part) =>
		part.textContent?.trim()
	);
}

describe('the states of a panel', () => {
	it.each([
		['its content', {}, [READ]],
		['that nothing is there', { empty: NOTHING }, [NOTHING]],
		['that it loads, whatever else it might say', { loading: true, empty: NOTHING }, [m.loading()]],
		['the problem alone while nothing is read', { problem: 'boom', loading: true }, ['boom']],
		['the problem above what was read before', { problem: 'boom' }, ['boom', READ]],
		[
			'the problem above an empty list read before',
			{ problem: 'boom', empty: NOTHING },
			['boom', NOTHING]
		]
	])('shows %s', (_, state, words) => {
		expect(shown(state)).toEqual(words);
	});

	it('tries again from the problem', async () => {
		const onretry = vi.fn();
		render(PanelState, { problem: 'boom', loading: false, onretry });
		await userEvent.click(screen.getByRole('button', { name: m.retry() }));
		expect(onretry).toHaveBeenCalledOnce();
	});
});
