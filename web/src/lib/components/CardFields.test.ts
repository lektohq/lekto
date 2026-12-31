import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { dueOf, dueText, type CardLine } from '#lib/card-fields.ts';
import { formatDate } from '#lib/i18n.ts';
import CardFields from './CardFields.svelte';

const TODAY = '2026-10-20';

/** An amount with its deadline on `day`, on one line. */
const pay = (day: string): CardLine => ({
	kind: 'pay',
	amount: '89,00 €',
	due: dueOf(day, TODAY),
	dueName: 'Fällig am'
});
const short = (day: string) => formatDate(day, { day: '2-digit', month: '2-digit' });

describe('CardFields', () => {
	it('marks a passed deadline with words and an icon, not colour alone', () => {
		const { container } = render(CardFields, { lines: [pay('2026-10-16')] });
		expect(screen.getByText(dueText(dueOf('2026-10-16', TODAY)), { exact: false })).toBeTruthy();
		expect(container.querySelector('svg')).not.toBeNull();
		expect(container.textContent).toContain('Fällig am:');
	});

	it('marks a deadline that is due soon with an icon too, a later one with none', () => {
		const icon = (day: string) =>
			render(CardFields, { lines: [pay(day)] }).container.querySelector('svg');
		expect(icon('2026-10-22')).not.toBeNull();
		expect(icon('2026-12-15')).toBeNull();
	});

	it('reads the day out with the words, in no tooltip, the line kept', () => {
		const { container } = render(CardFields, { lines: [pay('2026-10-16')] });
		const day = screen.getByText(short('2026-10-16'), { exact: false });
		expect(day.classList).toContain('sr-only');
		expect(container.querySelector('[title]')).toBeNull();
	});

	it('names the day once where the words already say it', () => {
		const { container } = render(CardFields, { lines: [pay('2026-11-15')] });
		expect(container.textContent?.split(short('2026-11-15'))).toHaveLength(2);
	});
});
