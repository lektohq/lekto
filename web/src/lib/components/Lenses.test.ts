import { render, screen, within } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { formatNumber } from '#lib/i18n.ts';
import { m } from '#lib/paraglide/messages.js';
import { lensOf } from '#lib/testing/documents.ts';
import Lenses from './Lenses.svelte';

const LENSES = [lensOf({ id: 'l1', name: 'Zu zahlen' }), lensOf({ id: 'l2', name: 'Steuer' })];

/** The links of the lenses' navigation, by their words. */
function links(): string[] {
	const nav = screen.getByRole('navigation', { name: m.lens_title() });
	return within(nav)
		.getAllByRole('link')
		.map((link) => link.textContent?.replace(/\s+/g, ' ').trim() ?? '');
}

describe('Lenses', () => {
	it('puts the trash right after all documents, with how many lie there, and the lenses after a line', () => {
		const { container } = render(Lenses, {
			lenses: LENSES,
			active: null,
			href: (lens) => `?lens=${lens.id}`,
			allHref: '/ui/documents',
			trashHref: '/ui/documents/trash',
			counts: { all: 1234, l1: 7, trash: 3 }
		});
		expect(links()).toEqual([
			`${m.lens_all()} ${formatNumber(1234)}`,
			`${m.trash_title()} 3`,
			'Zu zahlen 7',
			'Steuer'
		]);
		expect(
			screen.getByRole('link', { name: new RegExp(m.trash_title()) }).getAttribute('href')
		).toBe('/ui/documents/trash');
		expect(container.querySelectorAll('hr')).toHaveLength(1);
	});

	it('scrolls the lenses alone in a column of their own, all documents and the trash standing', () => {
		const many = Array.from({ length: 14 }, (_, index) =>
			lensOf({ id: `l${index}`, name: `Lens ${index}` })
		);
		const { container } = render(Lenses, {
			lenses: many,
			active: 'l12',
			href: (lens) => `?lens=${lens.id}`,
			allHref: '/ui/documents',
			trashHref: '/ui/documents/trash'
		});
		const columns = container.querySelectorAll('ul');
		expect(columns).toHaveLength(2);
		const [standing, scrolling] = [...columns];
		expect(within(standing).getAllByRole('link')).toHaveLength(2);
		expect(within(scrolling).getAllByRole('link')).toHaveLength(14);
		expect(scrolling.className).toContain('overflow-y-auto');
		expect(scrolling.className).toContain('max-h-');
		expect(scrolling.className).toContain('data-more-end:[mask-image:');
		expect(standing.className).not.toContain('overflow-y-auto');
		expect(within(scrolling).getByRole('link', { current: 'page' }).textContent).toContain(
			'Lens 12'
		);
	});

	it('shows no number for an empty trash, and no line without lenses', () => {
		const { container } = render(Lenses, {
			lenses: [],
			active: null,
			href: () => '',
			allHref: '/ui/documents',
			trashHref: '/ui/documents/trash',
			counts: { all: 12, trash: 0 }
		});
		expect(links()).toEqual([`${m.lens_all()} 12`, m.trash_title()]);
		expect(container.querySelector('hr')).toBeNull();
	});

	it('has no trash where none is given', () => {
		render(Lenses, {
			lenses: LENSES,
			active: 'l1',
			href: (lens) => `?lens=${lens.id}`,
			allHref: '/ui/documents'
		});
		expect(links()).toEqual([m.lens_all(), 'Zu zahlen', 'Steuer']);
	});

	it('puts the trash second among the chips too, with its number alone', () => {
		render(Lenses, {
			variant: 'chips',
			lenses: LENSES,
			active: 'l2',
			href: (lens) => `?lens=${lens.id}`,
			allHref: '/ui/documents',
			trashHref: '/ui/documents/trash',
			counts: { all: 1234, l1: 7, trash: 3 }
		});
		expect(links()).toEqual([m.lens_all(), `${m.trash_title()} 3`, 'Zu zahlen', 'Steuer']);
	});
});
