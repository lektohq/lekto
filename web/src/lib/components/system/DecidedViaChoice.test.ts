// The choice "Decided" of the page "System": its label names the group, wherever it stands.
import { render, screen, within } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import DecidedViaChoice from './DecidedViaChoice.svelte';

describe('the choice of decisions', () => {
	it('is a group named by its label, with all, in Lekto and over a token (WR-13)', () => {
		render(DecidedViaChoice, { value: 'token' });
		const group = screen.getByRole('group', { name: m.decided_by() });
		const options = within(group).getAllByRole('button');
		expect(options.map((option) => option.textContent?.trim())).toEqual([
			m.decided_by_all(),
			m.decided_by_session(),
			m.decided_by_token()
		]);
		expect(options.map((option) => option.getAttribute('aria-pressed'))).toEqual([
			'false',
			'false',
			'true'
		]);
	});

	it('names each of two on one page by its own label', () => {
		render(DecidedViaChoice);
		render(DecidedViaChoice);
		const groups = screen.getAllByRole('group', { name: m.decided_by() });
		expect(groups).toHaveLength(2);
		expect(groups[0].getAttribute('aria-labelledby')).not.toBe(
			groups[1].getAttribute('aria-labelledby')
		);
	});
});
