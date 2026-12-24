// The pages of a table: which items show, the page before and after, the numbers near by.
import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import Pagination from './Pagination.svelte';
import { openMenu } from '#lib/testing/layers.ts';

afterEach(() => localStorage.clear());

const range = (from: number, to: number, total: number) =>
	m.pagination_range({
		from: formatNumber(from),
		to: formatNumber(to),
		total: formatNumber(total)
	});

describe('the pagination', () => {
	it('says which items show and turns the pages', async () => {
		const onchange = vi.fn();
		render(Pagination, { page: 10, total: 1284, size: 50, onchange });
		expect(screen.getByText(range(451, 500, 1284))).toBeTruthy();
		const buttons = screen.getAllByRole('button').map((button) => button.textContent?.trim());
		expect(buttons).toEqual(['', '1', '9', '10', '11', '26', '']);
		expect(screen.getByRole('button', { name: m.pagination_page({ page: '10' }) })).toHaveProperty(
			'ariaCurrent',
			'page'
		);
		await userEvent.click(screen.getByRole('button', { name: m.pagination_next() }));
		await userEvent.click(screen.getByRole('button', { name: m.pagination_page({ page: '26' }) }));
		await userEvent.click(screen.getByRole('button', { name: m.pagination_page({ page: '10' }) }));
		expect(onchange.mock.calls).toEqual([[11], [26]]);
	});

	it('shows only the count on a single page', () => {
		render(Pagination, { page: 1, total: 6, size: 50, onchange: vi.fn() });
		expect(screen.getByText(range(1, 6, 6))).toBeTruthy();
		expect(screen.queryByRole('button')).toBeNull();
		render(Pagination, { page: 1, total: 0, size: 50, onchange: vi.fn() });
		expect(screen.getByText(range(0, 0, 0))).toBeTruthy();
	});

	it('offers the page sizes of a table and remembers the choice for it', async () => {
		const onsize = vi.fn();
		render(Pagination, {
			page: 1,
			total: 1284,
			size: 50,
			table: 'jobs',
			onchange: vi.fn(),
			onsize
		});
		await openMenu(screen.getByRole('button', { name: m.pagination_size({ size: '50' }) }));
		await screen.findByRole('menuitemradio', { name: m.pagination_size({ size: '25' }) });
		const sizes = screen.getAllByRole('menuitemradio');
		expect(sizes.map((item) => item.textContent?.trim())).toEqual(
			['25', '50', '100'].map((size) => m.pagination_size({ size }))
		);
		await userEvent.click(
			screen.getByRole('menuitemradio', { name: m.pagination_size({ size: '100' }) })
		);
		expect(onsize.mock.calls).toEqual([[100]]);
		expect(localStorage.getItem('lekto.page-size.jobs')).toBe('100');
	});

	it('offers no size while all items fit on the smallest page, nor without a table', () => {
		render(Pagination, { page: 1, total: 20, size: 50, table: 'jobs', onchange: vi.fn() });
		render(Pagination, { page: 1, total: 1284, size: 50, onchange: vi.fn() });
		expect(screen.queryByRole('button', { name: m.pagination_size({ size: '50' }) })).toBeNull();
	});
});
