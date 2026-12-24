// Text of a machine in its box: a region the keyboard reaches where it scrolls, line breaks kept.
import { render, screen } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import { describe, expect, it } from 'vitest';
import CodeBlock from './CodeBlock.svelte';

const TEXT = 'first\n  second';
const children = createRawSnippet(() => ({ render: () => `<span>${TEXT}</span>` }));

describe('a code block', () => {
	it('is a region of its name that the keyboard reaches', () => {
		render(CodeBlock, { label: 'The answer', class: 'max-h-40', children });
		const region = screen.getByRole('region', { name: 'The answer' });
		expect(region.tabIndex).toBe(0);
		expect(region.textContent).toBe(TEXT);
		expect(region.className).toMatch(/max-h-40/);
	});

	it('takes no focus without a name', () => {
		render(CodeBlock, { children });
		expect(screen.queryByRole('region')).toBeNull();
		expect(screen.getByText(/first/).closest('pre')?.getAttribute('tabindex')).toBeNull();
	});

	it('selects a secret as a whole', () => {
		render(CodeBlock, { secret: true, 'data-testid': 'secret', children });
		expect(screen.getByTestId('secret').className).toMatch(/break-all select-all/);
	});
});
