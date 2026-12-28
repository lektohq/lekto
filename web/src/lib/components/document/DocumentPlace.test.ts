import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import DocumentPlace from './DocumentPlace.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const arrow = (name: string) => screen.getByRole('link', { name }).getAttribute('href');

describe('DocumentPlace', () => {
	beforeEach(() => vi.mocked(goto).mockClear());

	it.each([
		['the inbox', 'inbox', 'list'],
		['the list', 'list', 'inbox']
	])('steps on in %s with J and back with K, as its arrows do', async (_name, from, other) => {
		const around = { position: 2, total: 3, previous: 'doc-1', next: 'doc-3' };
		const props = { inbox: null, list: null, [from]: around, [other]: null };
		render(DocumentPlace, props);
		const user = userEvent.setup();
		await user.keyboard('j');
		expect(goto).toHaveBeenLastCalledWith(arrow(m.doc_next()));
		expect(arrow(m.doc_next())).toContain('/documents/doc-3');
		await user.keyboard('k');
		expect(goto).toHaveBeenLastCalledWith(arrow(m.doc_previous()));
		expect(arrow(m.doc_previous())).toContain('/documents/doc-1');
	});

	it('stays at the last document with J', async () => {
		render(DocumentPlace, {
			inbox: { position: 3, total: 3, previous: 'doc-2', next: null },
			list: null
		});
		await userEvent.setup().keyboard('j');
		expect(goto).not.toHaveBeenCalled();
	});
});
