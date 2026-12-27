import { render, screen } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import PageImages from './PageImages.svelte';

// jsdom sees no element come into view: none does here.
beforeEach(() => {
	vi.stubGlobal(
		'IntersectionObserver',
		class {
			observe() {}
			unobserve() {}
			disconnect() {}
		}
	);
});

describe('the pages shown as images', () => {
	it.each([
		[undefined, Math.SQRT2],
		[90, 1 / Math.SQRT2],
		[180, Math.SQRT2],
		[270, 1 / Math.SQRT2]
	] as const)('turned by %s, leave a place as high as the turned page', (turn, shape) => {
		render(PageImages, { pages: [{ src: '/p/1', turn }], label: 'Scan' });
		const name = m.pdf_page({ current: formatNumber(1), total: formatNumber(1) });
		const { width, height } = screen.getByRole('img', { name }).style;
		expect(parseFloat(height) / parseFloat(width)).toBeCloseTo(shape);
	});
});
