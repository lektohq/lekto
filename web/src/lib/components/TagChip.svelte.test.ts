import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { tooltipOf } from '#lib/testing/tooltip.ts';
import { TONE_FILL } from '#lib/tones.ts';
import TagChip from './TagChip.svelte';

const tag = { id: 't1', name: 'Steuer', path: ['Finanzen', 'Steuer'], color: 'green' };

describe('TagChip as a toggle', () => {
	it('is a pressed button in its colour, ringed when chosen, its path as its tooltip', async () => {
		const onclick = vi.fn();
		const user = userEvent.setup();
		const { rerender } = render(TagChip, { tag, pressed: false, size: 'sm', onclick });
		const chip = screen.getByRole('button', { name: 'Steuer' });
		expect(chip.getAttribute('aria-pressed')).toBe('false');
		expect(chip.hasAttribute('title')).toBe(false);
		expect(await tooltipOf(user, chip)).toBe('Finanzen › Steuer');
		expect(chip.className).toContain('h-6');
		await userEvent.click(chip);
		expect(onclick).toHaveBeenCalledOnce();
		await rerender({ tag, pressed: true, size: 'md', onclick });
		expect(chip.getAttribute('aria-pressed')).toBe('true');
		expect(chip.className).toContain('h-8');
	});

	it('draws its choice within the pill, nothing beyond its edge', () => {
		const { rerender } = render(TagChip, { tag, pressed: true, size: 'sm' });
		const chip = screen.getByRole('button', { name: 'Steuer' });
		// 2 px of primary at the edge, 2 px of the card inside (DESIGN.md, "Chips").
		const tagged = chip.className.split(' ');
		expect(tagged).toEqual(
			expect.arrayContaining([
				'inset-ring-2',
				'inset-ring-primary',
				'ring-4',
				'ring-card',
				'ring-inset'
			])
		);
		expect(tagged.filter((name) => /^ring-offset|^ring-primary|^outline/.test(name))).toEqual([]);
		// A topic's own edge is the first of the 2 px.
		rerender({ tag, pressed: true, size: 'sm', look: 'topic' as const });
		const topic = chip.className.split(' ');
		expect(topic).toEqual(
			expect.arrayContaining([
				'border-primary',
				'inset-ring-1',
				'inset-ring-primary',
				'ring-3',
				'ring-inset'
			])
		);
		rerender({ tag, pressed: false, size: 'sm', look: 'topic' as const });
		expect(chip.className).not.toContain('inset-ring');
	});
});

describe('TagChip in a filter that leaves its tag out', () => {
	it('says so to a screen reader before its name', () => {
		render(TagChip, { tag, pressed: false, excluded: true });
		const toggle = screen.getByRole('button', { name: `${m.filter_not()} Steuer` });
		expect(toggle.getAttribute('aria-pressed')).toBe('mixed');
	});
});

describe('TagChip that shows a change', () => {
	it('is green where the tag comes, red and struck through where it goes, not in its colour', () => {
		for (const [change, tone, struck] of [
			['added', 'green', false],
			['removed', 'red', true]
		] as const) {
			const { unmount } = render(TagChip, { tag, change });
			const name = screen.getByText('Steuer');
			const chip = name.closest('.rounded-full')!;
			expect([...chip.classList]).toEqual(expect.arrayContaining(TONE_FILL[tone].split(' ')));
			expect(chip.getAttribute('style')).toBeNull();
			expect(name.classList.contains('line-through')).toBe(struck);
			unmount();
		}
	});
});

describe('TagChip that is removed', () => {
	const remove = () => screen.getByRole('button', { name: 'Steuer entfernen' }).className;

	it('lets its ✕ reach over a name that is only text, on a phone', () => {
		render(TagChip, { tag, onremove: () => {}, removeLabel: 'Steuer entfernen' });
		expect(remove()).toContain('max-sm:after:-left-2.5');
	});

	it('keeps the ✕ off a name that is a target itself', () => {
		const props = { tag, onremove: () => {}, removeLabel: 'Steuer entfernen' };
		const picked = render(TagChip, { ...props, onpick: () => {}, pickLabel: 'Steuer ändern' });
		expect(remove()).not.toContain('max-sm:after:-left-2.5');
		picked.unmount();
		render(TagChip, { ...props, interactive: true });
		expect(remove()).not.toContain('max-sm:after:-left-2.5');
	});

	it('keeps its ✕ off the edge of a small pill, as Chip does', () => {
		const props = {
			tag,
			look: 'topic' as const,
			size: 'sm' as const,
			removeLabel: 'Steuer entfernen'
		};
		const text = render(TagChip, { ...props, onremove: () => {} });
		// 16 px in the 24 px pill, 3 px clear of its edge all round (DESIGN.md, "Chips").
		const button = screen.getByRole('button', { name: 'Steuer entfernen' });
		expect(button.parentElement?.className.split(' ')).toEqual(
			expect.arrayContaining(['h-6', 'pl-2', 'pr-0.75'])
		);
		const classes = button.className.split(' ');
		expect(classes).toEqual(
			expect.arrayContaining([
				'size-4',
				'after:-inset-y-3.5',
				'after:-right-3.5',
				'max-sm:after:-left-3.5'
			])
		);
		expect(classes).not.toContain('size-6');
		expect(button.querySelector('svg')?.getAttribute('class')?.split(' ')).toContain('size-3');
		text.unmount();
		render(TagChip, { ...props, onremove: () => {}, onpick: () => {}, pickLabel: 'Ändern' });
		expect(remove().split(' ')).not.toContain('max-sm:after:-left-3.5');
	});
});

describe('TagChip as text', () => {
	it('says its path as its tooltip, a closed one that it is closed, never as a title', async () => {
		const user = userEvent.setup();
		const { unmount } = render(TagChip, { tag });
		const chip = screen.getByText('Steuer').closest('.rounded-full') as HTMLElement;
		expect(chip.hasAttribute('title')).toBe(false);
		expect(chip.hasAttribute('tabindex')).toBe(false);
		expect(await tooltipOf(user, chip)).toBe('Finanzen › Steuer');
		unmount();
		render(TagChip, { tag: { ...tag, closed: true } });
		const closed = screen.getByText('Steuer').closest('[data-closed]') as HTMLElement;
		expect(closed.hasAttribute('title')).toBe(false);
		expect(await tooltipOf(user, closed)).toBe(m.tag_closed_title({ path: 'Finanzen › Steuer' }));
	});

	it('brings its tooltip with the first pointer, not before: a list shows hundreds', async () => {
		const user = userEvent.setup();
		render(TagChip, { tag });
		const chip = screen.getByText('Steuer').closest('.rounded-full') as HTMLElement;
		// Until then it is the chip alone: no trigger, and no tooltip that waits to open.
		expect(chip.hasAttribute('data-tooltip-trigger')).toBe(false);
		// A finger opens no tooltip, so it brings none.
		await fireEvent.pointerEnter(chip, { pointerType: 'touch' });
		expect(chip.hasAttribute('data-tooltip-trigger')).toBe(false);
		// The hover that brings it opens it, on the chip that stood there.
		expect(await tooltipOf(user, chip)).toBe('Finanzen › Steuer');
		expect(chip.hasAttribute('data-tooltip-trigger')).toBe(true);
		expect(screen.getByText('Steuer').closest('.rounded-full')).toBe(chip);
	});
});

describe('TagChip in its colours', () => {
	it('draws a tag in its colour with its icon', async () => {
		const { container } = render(TagChip, {
			tag: { id: 'x', name: 'Health', path: ['Health'], icon: 'heart-pulse', color: 'pink' }
		});
		const chip = container.querySelector('[data-color="pink"]') as HTMLElement;
		expect(chip.getAttribute('style')).toContain(
			'--chip-bg: var(--tag-pink); --chip-fg: var(--tag-pink-foreground)'
		);
		expect(chip.className).toContain('bg-(--chip-bg)');
		await waitFor(() => expect(chip.querySelector('svg.lucide-heart-pulse')).not.toBeNull());
	});

	it('draws a closed tag muted with a hairline, its icon kept, none of its colour', async () => {
		const { container } = render(TagChip, {
			tag: {
				id: 'x',
				name: 'Steuer 2025',
				path: ['Steuer 2025'],
				icon: 'heart-pulse',
				color: '#FFFFFF',
				closed: true
			}
		});
		const chip = container.querySelector('[data-closed]') as HTMLElement;
		const classes = chip.className.split(/\s+/);
		// The shape of every chip, from `chipLook`.
		expect(classes).toEqual(
			expect.arrayContaining(['rounded-full', 'border', 'bg-muted', 'text-muted-foreground'])
		);
		expect(chip.getAttribute('style')).toBeNull();
		expect(chip.className).not.toContain('chip-');
		await waitFor(() => expect(chip.querySelector('svg.lucide-heart-pulse')).not.toBeNull());
	});

	it('mixes an own colour so that the writing stays readable in each theme', () => {
		render(TagChip, {
			tag: { id: 'x', name: 'Weiß', path: ['Weiß'], color: '#FFFFFF' },
			look: 'topic' as const
		});
		const chip = screen.getByText('Weiß').closest('.rounded-full') as HTMLElement;
		expect(chip.className).toContain('chip-own');
		expect(chip.className).toContain('rounded-full');
		const style = chip.getAttribute('style') ?? '';
		expect(style).toContain('--chip-own: #ffffff');
		const light = Number(/--chip-light: (\d+)%/.exec(style)?.[1]);
		expect(light).toBeLessThan(70);
	});

	it('keeps an uncoloured tag as it was', () => {
		render(TagChip, { tag: { id: 'x', name: 'Plain', path: ['Plain'] } });
		const chip = screen.getByText('Plain').closest('.rounded-full') as HTMLElement;
		expect(chip.getAttribute('style')).toBeNull();
		expect(chip.className).toContain('bg-secondary');
	});
});
