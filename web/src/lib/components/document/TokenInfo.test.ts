import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import type { Usage } from '#lib/usage.ts';
import TokenInfo from './TokenInfo.svelte';

const usage: Usage = {
	input: 4756,
	cached: 2534,
	written: 822,
	output: 605,
	thinking: 0,
	total: 5361,
	load: null,
	promptEval: null,
	generation: null,
	duration: null,
	extra: [['cache_creation_ephemeral_5m_input_tokens', '1511']],
	attempts: 1,
	requests: 2
};

describe('TokenInfo', () => {
	it('breaks a long key of the report after its underscores and keeps its figure', async () => {
		render(TokenInfo, { usage, model: 'claude-sonnet-5-5', id: 'tokens' });
		await userEvent.click(screen.getByRole('button', { name: m.tokens_details() }));
		const tip = await waitFor(() => {
			const found = document.querySelector<HTMLElement>('[data-info-tip]');
			expect(found).not.toBeNull();
			return found!;
		});
		const term = [...tip.querySelectorAll('dt')].find((dt) =>
			dt.textContent?.includes('cache_creation')
		)!;
		// The key reads as it came; it may break after each underscore (and anywhere, the CSS).
		expect(term.textContent?.trim()).toBe('cache_creation_ephemeral_5m_input_tokens');
		expect(term.querySelectorAll('wbr')).toHaveLength(5);
		expect(term.nextElementSibling?.textContent).toBe('1511');
		// The terms of Lekto's own figures are words, with nothing to break after.
		const input = [...tip.querySelectorAll('dt')].find(
			(dt) => dt.textContent?.trim() === m.tokens_input()
		)!;
		expect(input.querySelectorAll('wbr')).toHaveLength(0);
		expect(input.nextElementSibling?.textContent).toBe('4,756');
	});
});
