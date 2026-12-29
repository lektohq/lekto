import { afterEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { PAGES } from '#lib/addresses.ts';
import { returnTo } from '#lib/return-to.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { jumpTo, leaveDocument } from './way-back.ts';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));

afterEach(() => {
	vi.mocked(goto).mockReset();
	goTo('/ui/documents');
});

const PLACE = { offset: 500, key: 'd7' } as unknown as Parameters<typeof returnTo.rememberPlace>[1];

describe('leaving a document that is gone', () => {
	it('goes to the inbox where one stood in it', async () => {
		signIn('user');
		returnTo.rememberPlace('inbox', PLACE);
		await leaveDocument(true);
		expect(goto).toHaveBeenCalledOnce();
		const [href, options] = vi.mocked(goto).mock.lastCall!;
		expect(href).toBe(PAGES.inbox);
		expect(options?.state).toMatchObject({ place: PLACE });
	});

	it('goes back where a jump came from', async () => {
		signIn('user');
		const back = vi.spyOn(history, 'go').mockImplementation(() => {});
		await jumpTo('/ui/documents/d2', 'Mietvertrag');
		const [href, options] = vi.mocked(goto).mock.lastCall!;
		goTo(String(href), {}, options!.state);
		vi.mocked(goto).mockClear();
		await leaveDocument(false);
		expect(back).toHaveBeenCalledExactlyOnceWith(-1);
		expect(goto).not.toHaveBeenCalled();
	});
});
