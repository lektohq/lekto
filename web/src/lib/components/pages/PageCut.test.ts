import { render, screen } from '@testing-library/svelte';
import { expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import PageCut from './PageCut.svelte';

it('says whether the pages are cut here', async () => {
	const view = render(PageCut, { after: 2, cut: false, ontoggle: vi.fn() });
	const cut = screen.getByRole('button', { name: m.page_cut_after({ page: '2' }) });
	expect(cut.getAttribute('aria-pressed')).toBe('false');
	await view.rerender({ cut: true });
	expect(cut.getAttribute('aria-pressed')).toBe('true');
});
