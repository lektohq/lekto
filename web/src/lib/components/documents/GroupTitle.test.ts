import { render } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { describe, expect, it } from 'vitest';
import GroupTitle from './GroupTitle.svelte';

const children = createRawSnippet(() => ({ render: () => '<span>Kontakt prüfen</span>' }));

/** The icon and the dot before the words of a title of `tone`. */
function marks(tone: 'overdue' | 'intervene' | 'review' | 'new' | 'processing' | null) {
	const { container, unmount } = render(GroupTitle, { tone, children });
	const found = {
		icon: container.querySelector('svg')?.getAttribute('class') ?? null,
		dot: container.querySelector('span.rounded-full') !== null,
		heading: container.querySelector('h1, h2, h3, h4')?.className ?? ''
	};
	unmount();
	return found;
}

describe('GroupTitle', () => {
	it("starts a group of the inbox with the mark of its tone, its lane's icon or the dot", () => {
		expect(marks('intervene').icon).toContain('lucide-octagon-x');
		expect(marks('review').icon).toContain('lucide-triangle-exclamation-point');
		expect(marks('processing').icon).toContain('lucide-clock');
		expect(marks('processing').icon).toContain('text-muted-foreground');
		expect(marks('new')).toMatchObject({ icon: null, dot: true });
	});

	it('gives a group of the documents list its tone and no mark', () => {
		expect(marks(null)).toMatchObject({ icon: null, dot: false });
		const overdue = marks('overdue');
		expect(overdue).toMatchObject({ icon: null, dot: false });
		expect(overdue.heading).toContain('text-lane-red-foreground');
	});

	it('names after the count what the documents of a lens add up to', () => {
		const { container } = render(GroupTitle, { count: '3', sum: '589,00 €', children });
		expect(container.textContent?.replace(/\s+/g, ' ').trim()).toBe('Kontakt prüfen 3 589,00 €');
	});
});
