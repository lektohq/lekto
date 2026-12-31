import { fireEvent, render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import TagPickerList from './TagPickerList.svelte';
import { tagOf } from '#lib/testing/master-data.ts';

const topic = (id: string, name: string) => tagOf({ id, name, scope: 'topic' });

describe('TagPickerList', () => {
	it.each([
		['document', 'bg-secondary'],
		['contact', 'bg-background'],
		['document_type', 'bg-background'],
		['topic', 'bg-primary/10']
	] as const)('shows a tag of the scope %s as everywhere: %s', (scope, look) => {
		const tags = [{ ...topic('t1', 'Bank'), scope }];
		render(TagPickerList, { title: 'Tags', scope, tags, selected: [], onchange: () => {} });
		expect([...screen.getByText('Bank').closest('.rounded-full')!.classList]).toContain(look);
	});

	const tags = [topic('t1', 'Wohnung'), topic('t2', 'Auto')];

	it('tells a topic clicked once, not again by the change of its radio', async () => {
		const onpicked = vi.fn();
		// As its callers do: what it tells is chosen at once.
		const onchange = vi.fn((next: string[]) => void rerender({ selected: next }));
		const { rerender } = render(TagPickerList, {
			title: 'Themen',
			scope: 'topic',
			tags,
			selected: [],
			onchange,
			onpicked,
			single: true
		});
		await userEvent.setup().click(screen.getByText('Auto'));
		expect(onchange.mock.calls).toEqual([[['t2']]]);
		expect(onpicked).toHaveBeenCalledTimes(1);
	});

	it('moves the choice of a topic by the keys without telling that it is made', async () => {
		const user = userEvent.setup();
		const onpicked = vi.fn();
		const onchange = vi.fn();
		render(TagPickerList, {
			title: 'Themen',
			scope: 'topic',
			tags,
			selected: ['t1'],
			onchange,
			onpicked,
			single: true
		});
		screen.getByRole('radio', { name: 'Wohnung' }).focus();
		await user.keyboard('{ArrowDown}');
		expect(onchange).toHaveBeenCalledExactlyOnceWith(['t2']);
		expect(onpicked).not.toHaveBeenCalled();
	});

	it('tells nothing for the change of the topic chosen already', async () => {
		// The click told the topic and the caller chose it before the change arrives.
		const onchange = vi.fn();
		render(TagPickerList, {
			title: 'Themen',
			scope: 'topic',
			tags,
			selected: ['t2'],
			onchange,
			single: true
		});
		await fireEvent.change(screen.getByRole('radio', { name: 'Auto' }));
		expect(onchange).not.toHaveBeenCalled();
	});
});
