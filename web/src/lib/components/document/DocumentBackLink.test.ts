import { render, screen } from '@testing-library/svelte';
import { userEvent } from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { m } from '#lib/paraglide/messages.js';
import { returnTo } from '#lib/return-to.svelte.ts';
import { session } from '#lib/session.svelte.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import DocumentBackLink from './DocumentBackLink.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

afterEach(() => {
	session.clear();
	goTo('/ui/inbox');
});

describe('DocumentBackLink', () => {
	it('goes back in the history to the place a jump came from, naming it, by Esc too', async () => {
		const back = vi.spyOn(history, 'go').mockImplementation(() => {});
		goTo('/ui/documents/a', {}, { from: { label: 'Eingang' } });
		render(DocumentBackLink, { inbox: true });
		await userEvent.click(screen.getByRole('link', { name: m.back_to({ place: 'Eingang' }) }));
		expect(back).toHaveBeenCalledExactlyOnceWith(-1);
		await userEvent.keyboard('{Escape}');
		expect(back).toHaveBeenCalledTimes(2);
		expect(goto).not.toHaveBeenCalled();
	});

	it('names no place someone else jumped from', () => {
		signIn('user', { id: 'u2' });
		goTo('/ui/documents/a', {}, { from: { label: 'Mietvertrag' }, by: 'u1' });
		render(DocumentBackLink, { inbox: false });
		expect(screen.getByRole('link', { name: m.nav_documents() })).toBeTruthy();
		expect(document.body.textContent).not.toContain('Mietvertrag');
	});

	it('leads to the inbox or the list as it was left without a jump', () => {
		goTo('/ui/documents/a');
		render(DocumentBackLink, { inbox: true });
		const way = (name: string) => screen.getByRole('link', { name }).getAttribute('href');
		expect(way(m.nav_inbox())).toBe('/ui/inbox');
		returnTo.rememberDocuments(
			{ pathname: '/ui/documents', search: '?status=review' },
			{ words: '' }
		);
		render(DocumentBackLink, { inbox: false });
		expect(way(m.nav_documents())).toBe('/ui/documents?status=review');
	});

	it.each([
		['the link', () => userEvent.click(screen.getByRole('link', { name: m.nav_inbox() }))],
		['Esc', () => userEvent.keyboard('{Escape}')]
	])('comes to the place in the inbox one left, by %s', async (_name, go) => {
		returnTo.rememberPlace('inbox', { y: 400 });
		goTo('/ui/documents/a');
		render(DocumentBackLink, { inbox: true });
		await go();
		expect(goto).toHaveBeenCalledExactlyOnceWith('/ui/inbox', {
			state: { place: { y: 400 } },
			persistState: true
		});
	});
});
