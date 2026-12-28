// What stands over the log of an intake channel.
import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { isOff } from '#lib/testing/greyed.ts';
import ChannelLogBar from './ChannelLogBar.svelte';

describe('the note on waiting items', () => {
	it.each([
		{ of: 'a running channel', enabled: true, running: false, run: 'ready' },
		{ of: 'a channel that runs now', enabled: true, running: true, run: 'held' },
		{ of: 'a paused channel', enabled: false, running: false, run: 'none' }
	])('offers the next run of $of as it can be', ({ enabled, running, run }) => {
		render(ChannelLogBar, {
			waiting: '2 waiting',
			enabled,
			runLabel: 'Run',
			running,
			onrun: vi.fn(),
			view: 'all',
			views: [],
			onview: vi.fn(),
			rules: null,
			rule: '',
			onrule: vi.fn()
		});
		const button = screen.queryByRole('button', { name: 'Run' });
		expect(button ? (isOff(button) ? 'held' : 'ready') : 'none').toBe(run);
	});
});
