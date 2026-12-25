import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { Filing, FilingOption } from '#lib/filing.ts';
import { m } from '#lib/paraglide/messages.js';
import { documentOf, openCheck, OWNER } from '#lib/testing/documents.ts';
import { isOff } from '#lib/testing/greyed.ts';
import { lookupOf } from '#lib/testing/master-data.ts';
import FilingBox from './FilingBox.svelte';

const option = (title: string, choosable: boolean): FilingOption => ({
	value: title,
	kind: 'move',
	title,
	chips: [],
	consequence: '',
	choosable,
	suggested: false
});

const filing: Filing = {
	check: openCheck('space', 'two fit'),
	suggestion: null,
	disagree: true,
	status: 'open',
	lead: 'Two spaces fit.',
	options: [option('Familie', true), option('Kanzlei', false)]
};

const props = {
	document: documentOf(),
	lookup: lookupOf({}),
	viewer: { id: OWNER, admin: false },
	otherOptions: [{ value: 'club', label: 'Verein' }],
	canMove: true
};

/** The choices that take a click now, by their title. */
const free = () =>
	screen
		.getAllByRole('radio')
		.filter((radio) => !isOff(radio))
		.map((radio) => radio.closest('label')!.querySelector('.font-semibold')!.textContent?.trim());

describe('where a document lies', () => {
	it('takes only a space the person may put it into, and from a reader none', async () => {
		const { rerender } = render(FilingBox, { ...props, filing, editable: true });
		expect(free()).toEqual(['Familie', m.filing_other()]);
		expect(screen.getAllByText(m.filing_unavailable())).toHaveLength(1);
		await rerender({ editable: false });
		expect(free()).toEqual([]);
	});

	it('is changed by its editors alone', async () => {
		const onmove = vi.fn();
		const { rerender } = render(FilingBox, { ...props, editable: true, onmove });
		await userEvent.click(screen.getByRole('button', { name: m.filing_move_action() }));
		expect(onmove).toHaveBeenCalledOnce();
		await rerender({ editable: false });
		expect(screen.queryByRole('button', { name: m.filing_move_action() })).toBeNull();
	});
});
