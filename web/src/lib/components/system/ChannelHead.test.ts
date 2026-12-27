// The head of the page of an intake channel.
import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { systemHref } from '#lib/addresses.ts';
import { m } from '#lib/paraglide/messages.js';
import ChannelHead from './ChannelHead.svelte';

describe('the head of a channel', () => {
	it.each([
		['running', true, true],
		['paused', false, false],
		['not signed in', true, false]
	])('offers the next run of a %s one only while it runs', (_, enabled, ready) => {
		render(ChannelHead, {
			title: 'Scanner',
			channel: {
				enabled,
				ready,
				status: { tone: 'green', label: 'OK' },
				summary: '',
				error: null,
				cautions: []
			},
			runLabel: 'Run',
			running: false,
			deleteLabel: 'Delete',
			onrun: vi.fn(),
			onedit: vi.fn(),
			ondelete: vi.fn()
		});
		expect(screen.queryByRole('button', { name: 'Run' }) !== null).toBe(ready);
		expect(screen.queryByText(m.mailbox_paused()) === null).toBe(enabled);
		const back = screen.getByRole('link', { name: m.system_tab_intake() });
		expect(back.getAttribute('href')).toBe(systemHref('intake'));
	});
});
