import { describe, expect, it } from 'vitest';
import { buttonVariants } from '#lib/components/ui/button/index.ts';
import { cn } from '#lib/utils.ts';
import css from '../app.css?raw';
import { BORDER_WIDTHS, TEXT_STEPS, tv } from './tailwind.ts';

describe('class merging', () => {
	it('knows every font size and every width of an edge that app.css adds', () => {
		const added = (pattern: RegExp) => new Set([...css.matchAll(pattern)].map(([, name]) => name));
		expect(added(/--text-(\w+(?:-\w+)*):/g)).toEqual(new Set(TEXT_STEPS));
		const widths = added(/@utility border-([\w-]+) \{[^}]*\bborder-width:/g);
		expect(widths).toEqual(new Set(BORDER_WIDTHS));
	});

	it('keeps a text colour beside a step of the type scale', () => {
		for (const step of TEXT_STEPS) {
			expect(cn('text-primary-foreground', `text-${step}`)).toBe(
				`text-primary-foreground text-${step}`
			);
		}
		// Two steps are still one size: the last wins.
		expect(cn('text-sm', 'text-meta')).toBe('text-meta');
		expect(cn('text-field', 'text-2xl')).toBe('text-2xl');
	});

	it('keeps the colour of an edge beside the width of a dot', () => {
		// `border-dot` is a width: it stays beside the edge's colour, and a width replaces it.
		expect(cn('border-dot', 'border-lane-yellow-foreground bg-lane-yellow')).toBe(
			'border-dot border-lane-yellow-foreground bg-lane-yellow'
		);
		expect(cn('border-dot border-muted-foreground', 'border-2')).toBe(
			'border-muted-foreground border-2'
		);
	});

	it('merges the classes of a variant as those of `cn`', () => {
		const look = tv({
			base: 'border-dot p-2 text-sm',
			variants: { size: { small: 'text-meta' }, edge: { blue: 'border-brand' } }
		});
		expect(look({ size: 'small', edge: 'blue' })).toBe('border-dot p-2 text-meta border-brand');
		expect(look({ size: 'small', class: 'p-1 text-title' })).toBe('border-dot p-1 text-title');
	});

	it('keeps the primary button light on petrol in every size', () => {
		for (const size of ['default', 'sm', 'lg'] as const) {
			expect(buttonVariants({ variant: 'default', size })).toContain('text-primary-foreground');
		}
	});
});
