import { render, screen, waitFor } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import type { Tag } from '#lib/masterdata.svelte.ts';
import { SEPARATOR } from '#lib/tags.ts';
import NamesLine from './NamesLine.svelte';
import TagChips from './TagChips.svelte';
import { lookupOf, tagAt } from '#lib/testing/master-data.ts';
import { tooltipOf } from '#lib/testing/tooltip.ts';

const tag = (
	id: string,
	path: string[],
	parent: string | null,
	scope: Tag['scope'],
	shown: boolean
) => tagAt(id, path, parent, { scope, shown });

const lookup = lookupOf({
	contacts: [{ id: 'c1', name: 'Nord', group_ids: ['g2'] }],
	documentTypes: [{ id: 'k1', name: 'Invoice', group_ids: ['g3'] }],
	tags: [
		tag('t1', ['Insurance'], null, 'document', true),
		tag('t2', ['Insurance', 'Health'], 't1', 'document', true),
		tag('t3', ['Paid'], null, 'document', false),
		tag('g1', ['Insurer'], null, 'contact', true),
		tag('g2', ['Insurer', 'Health insurer'], 'g1', 'contact', false),
		tag('g3', ['Bills'], null, 'document_type', false),
		tag('p1', ['Versicherung'], null, 'topic', true),
		tag('p2', ['Versicherung', 'Kranken'], 'p1', 'topic', true)
	],
	fields: [],
	spaces: [],
	users: []
});

describe('TagChips', () => {
	it('shows the shown tags by their own names, the path as tooltip', async () => {
		const user = userEvent.setup();
		render(TagChips, { document: { tag_ids: ['t2', 't3'] }, lookup });
		const chip = screen.getByText('Health').closest('.rounded-full') as HTMLElement;
		expect(chip.hasAttribute('title')).toBe(false);
		expect(await tooltipOf(user, chip)).toBe(`Insurance${SEPARATOR}Health`);
		expect(screen.queryByText('Paid')).toBeNull(); // hidden
	});

	it('tells the path of a topic and of a tag on a tap, where they are interactive', () => {
		render(TagChips, {
			document: { tag_ids: ['t2'], topic_id: 'p2' },
			lookup,
			interactive: true
		});
		for (const path of [`Versicherung${SEPARATOR}Kranken`, `Insurance${SEPARATOR}Health`]) {
			expect(screen.getByRole('button', { name: path })).toBeTruthy();
		}
	});

	it('shows the topic first, with an edge, all as pills', async () => {
		const user = userEvent.setup();
		const { container } = render(TagChips, {
			document: { tag_ids: ['t2'], topic_id: 'p2' },
			lookup
		});
		const chips = [...container.querySelectorAll<HTMLElement>('.rounded-full')];
		expect(chips.map((chip) => chip.textContent?.trim())).toEqual(['Kranken', 'Health']);
		expect(chips[0].className).toContain('rounded-full');
		expect(chips[0].className).toMatch(/(^| )border( |$)/);
		expect(chips[1].className).toContain('rounded-full');
		expect(await tooltipOf(user, chips[0])).toBe(`Versicherung${SEPARATOR}Kranken`);
	});
});

describe('NamesLine', () => {
	it('shows the shown groups next to the contact and the type', () => {
		const { container } = render(NamesLine, {
			parts: [
				{ name: 'Nord', groupIds: ['g2'] },
				{ name: 'Invoice', groupIds: ['g3'] }
			],
			date: '16.10.2026',
			tags: lookup.tags
		});
		// The contact's group is hidden, the one above it shown; the type's group is hidden.
		const text = [...container.querySelectorAll('span')]
			.filter((span) => span.children.length === 0)
			.map((span) => span.textContent?.trim());
		expect(text).toEqual(['Nord', 'Insurer', '·', 'Invoice', '·', '16.10.2026']);
		expect(screen.queryByText('Bills')).toBeNull();
	});

	it('shows the contact with its initials and the type with its icon', async () => {
		const { container } = render(NamesLine, {
			parts: [
				{ name: 'Nord', avatar: { name: 'Nord Muster Versicherung', logo: null } },
				{ name: 'Invoice', icon: 'receipt' }
			],
			tags: []
		});
		expect(container.querySelector('[data-initials]')?.textContent?.trim()).toBe('NV');
		await waitFor(() => expect(container.querySelector('svg.lucide-receipt')).not.toBeNull());
	});
});
