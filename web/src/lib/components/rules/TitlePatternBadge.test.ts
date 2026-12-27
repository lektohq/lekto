import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it } from 'vitest';
import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import TitlePatternBadge from './TitlePatternBadge.svelte';

const props = { documentTypeId: 't1', name: 'Rechnung', ruleId: 'r1' };
const words = m.rule_title_pattern_of({ type: 'Rechnung' });

afterEach(() => session.clear());

describe('the badge of a title pattern', () => {
	it('opens the type for an admin, with a hit area a finger tall on a phone', () => {
		signIn('admin');
		render(TitlePatternBadge, props);
		// 16 px of text: 12 px above and below with a mouse, a finger's 44 px on a phone.
		expect(screen.getByRole('button', { name: words }).className.split(' ')).toEqual(
			expect.arrayContaining(['after:absolute', 'after:-inset-y-3', 'max-sm:hit-area'])
		);
	});

	it('opens the type of the pattern, for the rule it stands at', async () => {
		signIn('admin');
		render(TitlePatternBadge, props);
		await userEvent.setup().click(screen.getByRole('button', { name: words }));
		expect(masterDataDialogs.request).toEqual({
			kind: 'document-types',
			item: 't1',
			fromRule: 'r1'
		});
		masterDataDialogs.close();
	});

	it('is cut within its row, for a long name not to widen the page', () => {
		for (const role of ['admin', 'user'] as const) {
			signIn(role);
			const { unmount } = render(TitlePatternBadge, props);
			const text = screen.getByText(words);
			expect(text.className).toContain('truncate');
			expect(text.closest('[data-slot="badge"]')?.className).toContain('max-w-full');
			unmount();
		}
	});

	it('is words alone for everyone else', () => {
		signIn('user');
		render(TitlePatternBadge, props);
		expect(screen.queryByRole('button')).toBeNull();
		expect(screen.getByText(words)).toBeTruthy();
	});
});
