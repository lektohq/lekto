import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { createRawSnippet } from 'svelte';
import { describe, expect, it, vi } from 'vitest';
import {
	attributesOf,
	components,
	elementsOf,
	nodesOf,
	offenders,
	tagOf,
	type Node
} from '../../../../../tests/sources.ts';
import Button, { buttonVariants, type ButtonSize } from './button.svelte';

const children = createRawSnippet(() => ({ render: () => `<span>Speichern</span>` }));

describe('a button while its action runs', () => {
	it('is held and says so, but keeps the focus', async () => {
		const onclick = vi.fn();
		const props = $state({ children, onclick, busy: false });
		render(Button, props);
		const button = screen.getByRole('button', { name: 'Speichern' }) as HTMLButtonElement;
		button.focus();
		await userEvent.click(button);
		expect(onclick).toHaveBeenCalledTimes(1);

		props.busy = true;
		await waitFor(() => expect(button.getAttribute('aria-disabled')).toBe('true'));
		expect(button.disabled).toBe(false);
		expect(document.activeElement).toBe(button);
		await userEvent.click(button);
		await userEvent.keyboard('{Enter}');
		expect(onclick).toHaveBeenCalledTimes(1);

		props.busy = false;
		await waitFor(() => expect(button.hasAttribute('aria-disabled')).toBe(false));
		await userEvent.click(button);
		expect(onclick).toHaveBeenCalledTimes(2);
	});

	it('does not submit its form while it is held', async () => {
		const submitted = vi.fn((event: Event) => event.preventDefault());
		const form = document.createElement('form');
		form.addEventListener('submit', submitted);
		document.body.append(form);
		render(Button, { target: form, props: { children, type: 'submit', busy: true } });
		await fireEvent.click(screen.getByRole('button', { name: 'Speichern' }));
		expect(submitted).not.toHaveBeenCalled();
		form.remove();
	});

	it.each(['busy', 'disabled'] as const)(
		'leads nowhere as a link that is %s, by a middle click or its menu either',
		async (held) => {
			const props = $state({ children, href: '/ui/rules', busy: false, disabled: false });
			render(Button, props);
			const link = screen.getByRole('link', { name: 'Speichern' });
			expect(link.getAttribute('href')).toBe('/ui/rules');
			props[held] = true;
			await waitFor(() => expect(link.hasAttribute('href')).toBe(false));
			expect(link.getAttribute('aria-disabled')).toBe('true');
		}
	);

	it('is what every button of the app takes for it, never `disabled`', () => {
		// `busy`, `busy !== null`, `run.busy`, or the name the code has for it, alone or as one of
		// several reasons (`empty || busy`).
		const RUNS = /^(?:\w+\.)*(?:busy|checking|deleting|running|saving|sending|testing)\b/;
		const isBusy = (code: Node, source: string): boolean =>
			code.operator === '||'
				? [code.left, code.right].some((side) => isBusy(side as Node, source))
				: RUNS.test(source.slice(code.start as number, code.end as number));
		const still = (source: string) => {
			const hit = elementsOf(source, 'Button', 'IconButton').find((node) =>
				attributesOf(node)
					.filter(({ name }) => name === 'disabled')
					.flatMap(({ value }) => nodesOf(value, ({ type }) => type === 'ExpressionTag'))
					.some(({ expression }) => isBusy(expression as Node, source))
			);
			return hit ? tagOf(hit, source) : null;
		};
		for (const sample of [
			'<Button disabled={busy}>x</Button>',
			'<Button onclick={() => retry(job)} disabled={busy !== null}>x</Button>',
			'<IconButton {label} disabled={!value || run.busy || over}>x</IconButton>',
			'<Button disabled={!form.path || dialog.testing}>x</Button>'
		]) {
			expect(still(sample), sample).not.toBeNull();
		}
		for (const sample of [
			'<Button {busy} disabled={!value || over} onclick={() => save(busy)}>x</Button>',
			"<Button busy={busy === 'take'} disabled={acting && busy !== 'take'}>x</Button>",
			'<Button {busy} disabled={loading || chosen === 0}>x</Button>',
			'<!-- <Button disabled={busy}> --><Button disabled>x</Button>'
		]) {
			expect(still(sample), sample).toBeNull();
		}
		expect(offenders(still, { files: components })).toEqual([]);
	});
});

describe('the sizes of a button on a phone', () => {
	// web/DESIGN.md, "Touch targets": 44 px for a finger, drawn or as an invisible hit area.
	const SIZES: ButtonSize[] = ['default', 'sm', 'sm-phone-icon', 'lg', 'icon', 'icon-sm', 'stack'];
	const TALL = /(?:^|\s)(?:max-sm:)?(?:h|size)-(?:11|12|14)(?:\s|$)/;

	it.each(SIZES)('%s is a finger tall, or has a hit area that is', (size) => {
		const classes = buttonVariants({ size });
		expect(TALL.test(classes) || classes.split(' ').includes('max-sm:hit-area')).toBe(true);
	});

	it('is a finger wide as `sm-phone-icon`, whose word is for a screen reader there', () => {
		const classes = buttonVariants({ size: 'sm-phone-icon' }).split(' ');
		expect(classes).toEqual(expect.arrayContaining(['max-sm:w-11', 'max-sm:px-0']));
	});
});
