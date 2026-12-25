import { waitFor } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { session } from '#lib/session.svelte.ts';
import { fakeApi, held, problem } from '#lib/testing/api.ts';
import { signIn } from '#lib/testing/session.ts';
import { tokenOf } from '#lib/testing/users.ts';
import { tokens, tokensChanged } from './tokens.svelte.ts';

function api(list: () => unknown) {
	const fetchMock = fakeApi({ 'GET /api/v1/auth/tokens': list });
	vi.stubGlobal('fetch', fetchMock);
	return fetchMock;
}

afterEach(() => session.clear());

describe('the tokens, read once for all that show them', () => {
	it('asks once however many ask, and again after a change', async () => {
		signIn('user', { id: 'once' });
		const fetchMock = api(() => [tokenOf('read')]);
		// The list of the tab and the shortcut's card beside it, in one tick.
		await Promise.all([tokens.load(), tokens.load()]);
		await tokens.load();
		expect(fetchMock).toHaveBeenCalledTimes(1);
		expect(tokens.list).toEqual([tokenOf('read')]);
		expect(tokens.hasUploadToken).toBe(false);

		api(() => [tokenOf('read'), tokenOf('upload')]);
		tokensChanged();
		await tokens.load();
		expect(tokens.hasUploadToken).toBe(true);
	});

	it('is without a revoked one at once, and asks again', async () => {
		signIn('user', { id: 'revoking' });
		api(() => [tokenOf('read'), tokenOf('upload')]);
		await tokens.load();
		const fetchMock = api(() => []);
		tokens.revoked('upload');
		expect(tokens.list).toEqual([tokenOf('read')]);
		await tokens.load();
		expect(fetchMock).toHaveBeenCalledTimes(1);
		expect(tokens.list).toEqual([]);
	});

	it('is without any at once when all are revoked, and asks again', async () => {
		signIn('user', { id: 'revoking-all' });
		api(() => [tokenOf('read'), tokenOf('upload')]);
		await tokens.load();
		const fetchMock = api(() => []);
		tokens.revoked();
		expect(tokens.list).toEqual([]);
		expect(tokens.hasUploadToken).toBe(false);
		await tokens.load();
		expect(fetchMock).toHaveBeenCalledTimes(1);
	});

	it('reads them again for the cards that open, once for those that open together', async () => {
		signIn('user', { id: 'opening' });
		api(() => []);
		await tokens.load();
		const read = held();
		const fetchMock = api(read.route);
		const opened = Promise.all([tokens.load(true), tokens.load(), tokens.load(true)]);
		await waitFor(() => expect(read.asked).toBe(1));
		// What was read before stays meanwhile.
		expect(tokens.list).toEqual([]);
		read.answer([tokenOf('upload')]);
		await opened;
		expect(tokens.hasUploadToken).toBe(true);
		expect(fetchMock).toHaveBeenCalledTimes(1);
	});

	it('reads them anew for another user', async () => {
		signIn('user', { id: 'first' });
		api(() => [tokenOf('upload')]);
		await tokens.load();
		expect(tokens.hasUploadToken).toBe(true);
		signIn('user', { id: 'second' });
		const fetchMock = api(() => []);
		await tokens.load();
		expect(fetchMock).toHaveBeenCalledTimes(1);
		expect(tokens.hasUploadToken).toBe(false);
	});

	it('keeps the list a later read does not bring, for the same user alone', async () => {
		signIn('user', { id: 'third' });
		api(() => [tokenOf('read')]);
		await tokens.load();
		api(() => problem(500));
		tokensChanged();
		await tokens.load();
		expect(tokens.list).toEqual([tokenOf('read')]);
		expect(tokens.failure).not.toBeNull();
		// Not known: the change may have been one that uploads.
		expect(tokens.hasUploadToken).toBeNull();
		signIn('user', { id: 'fourth' });
		await tokens.load();
		expect(tokens.list).toBeNull();
	});

	it('drops the list of the user before that comes late', async () => {
		signIn('user', { id: 'before' });
		const late = held();
		api(late.route);
		const first = tokens.load();
		await waitFor(() => expect(late.asked).toBe(1));
		signIn('user', { id: 'after' });
		api(() => []);
		await tokens.load();
		late.answer([tokenOf('upload')]);
		await first;
		expect(tokens.list).toEqual([]);
	});

	it('drops the failure of the user before that comes late', async () => {
		signIn('user', { id: 'left' });
		const late = held();
		api(late.route);
		const first = tokens.load();
		await waitFor(() => expect(late.asked).toBe(1));
		signIn('user', { id: 'next' });
		api(() => [tokenOf('upload')]);
		await tokens.load();
		late.answer(problem(500));
		await first;
		expect(tokens.failure).toBeNull();
		expect(tokens.hasUploadToken).toBe(true);
	});

	it('does not know whether one uploads when the read failed, and reads again on request', async () => {
		signIn('user', { id: 'failing' });
		api(() => problem(500));
		await tokens.load();
		// One answer for the card and the upload dialog: not known, each says what that means.
		expect(tokens.hasUploadToken).toBeNull();
		expect(tokens.failure).not.toBeNull();
		const fetchMock = api(() => [tokenOf('upload')]);
		await tokens.load();
		expect(fetchMock).not.toHaveBeenCalled();
		await tokens.load(true);
		expect(tokens.failure).toBeNull();
		expect(tokens.hasUploadToken).toBe(true);
	});
});
