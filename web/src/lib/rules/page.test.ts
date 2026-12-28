import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { calls, fakeApi, masterData, problem, refusal } from '#lib/testing/api.ts';
import { RuleLoader } from './page.svelte.ts';

const lookups = (api: ReturnType<typeof fakeApi>) =>
	calls(api).filter((call) => call === 'GET /api/v1/users').length;

describe('the loader of a rule page', () => {
	it('loads the data beside the master data, kept until asked for anew', async () => {
		const api = fakeApi(masterData());
		vi.stubGlobal('fetch', api);
		const loader = new RuleLoader();
		const then = vi.fn();
		await loader.load(() => Promise.resolve('first'), then);
		expect(then).toHaveBeenCalledWith('first', loader.lookup);
		expect(loader.lookup?.users).toEqual([]);
		expect(loader.problem).toBeNull();
		expect(lookups(api)).toBe(1);

		await loader.load(() => Promise.resolve('second'), then);
		expect(lookups(api)).toBe(1);
		await loader.load(() => Promise.resolve('third'), then, { fresh: true });
		expect(lookups(api)).toBe(2);
		expect(then).toHaveBeenCalledTimes(3);
	});

	it('drops an answer a later load overtook', async () => {
		vi.stubGlobal('fetch', fakeApi(masterData()));
		const loader = new RuleLoader();
		let release = () => {};
		const slow = new Promise<string>((resolve) => (release = () => resolve('slow')));
		const then = vi.fn();
		const first = loader.load(() => slow, then);
		await loader.load(() => Promise.resolve('fast'), then);
		release();
		await first;
		expect(then).toHaveBeenCalledTimes(1);
		expect(then).toHaveBeenCalledWith('fast', loader.lookup);
	});

	it('says what went wrong, and clears it with the next load that works', async () => {
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/users': () => problem(500, { detail: 'the database is down' })
			})
		);
		const loader = new RuleLoader();
		const then = vi.fn();
		await loader.load(() => Promise.resolve('data'), then);
		expect(then).not.toHaveBeenCalled();
		expect(loader.problem).toContain('the database is down');
		expect(loader.lookup).toBeNull();

		vi.stubGlobal('fetch', fakeApi(masterData()));
		await loader.load(() => Promise.resolve('data'), then);
		expect(loader.problem).toBeNull();
		expect(then).toHaveBeenCalledOnce();
	});

	it('keeps a problem while it tries again, and drops it as the page asks for another rule', async () => {
		vi.stubGlobal('fetch', fakeApi(masterData()));
		const loader = new RuleLoader();
		const waiting = () => new Promise<never>(() => {});
		const data = vi.fn(waiting).mockRejectedValueOnce(refusal(500));
		await loader.load(data, vi.fn());
		const said = loader.problem;
		expect(said).not.toBeNull();
		loader.retry();
		expect(data).toHaveBeenCalledTimes(2);
		expect(loader.problem).toBe(said);

		void loader.load(waiting, vi.fn());
		expect(loader.problem).toBeNull();
	});

	it('offers no retry for a rule that is not there, in the words of its kind', async () => {
		vi.stubGlobal('fetch', fakeApi(masterData()));
		const gone = () => Promise.reject(refusal(404));
		const loader = new RuleLoader();
		await loader.load(gone, vi.fn());
		expect(loader.problem).toBe(m.rule_not_found());
		expect(loader.final).toBe(true);
		expect(loader.onretry).toBeUndefined();

		const mail = new RuleLoader(undefined, m.mail_rule_not_found);
		await mail.load(gone, vi.fn());
		expect(mail.problem).toBe(m.mail_rule_not_found());

		// The next load that works brings the retry back.
		const data = vi.fn(() => Promise.resolve('data'));
		await loader.load(data, vi.fn());
		expect(loader.final).toBe(false);
		loader.onretry?.();
		expect(data).toHaveBeenCalledTimes(2);
	});

	it('refuses what is not the caller’s to use, without a retry', async () => {
		vi.stubGlobal('fetch', fakeApi(masterData()));
		const loader = new RuleLoader();
		await loader.load(
			() => Promise.resolve('data'),
			() => loader.refuse(m.error_forbidden())
		);
		expect(loader.problem).toBe(m.error_forbidden());
		expect(loader.onretry).toBeUndefined();
	});

	it('takes the master data of its kind, and drops a late answer there too', async () => {
		const own = vi.fn(async () => ({ mailboxes: ['Haushalt'] }));
		const loader = new RuleLoader(own);
		let release = () => {};
		const slow = new Promise<string>((resolve) => (release = () => resolve('slow')));
		const then = vi.fn();
		const first = loader.load(() => slow, then);
		await loader.load(() => Promise.resolve('fast'), then);
		release();
		await first;
		expect(then).toHaveBeenCalledOnce();
		expect(then).toHaveBeenCalledWith('fast', { mailboxes: ['Haushalt'] });
		expect(own).toHaveBeenCalledTimes(2); // both started before one had loaded it
	});

	it('drops a late failure as it drops a late answer', async () => {
		vi.stubGlobal('fetch', fakeApi(masterData()));
		const loader = new RuleLoader();
		const slow = Promise.withResolvers<string>();
		const first = loader.load(() => slow.promise, vi.fn());
		await loader.load(() => Promise.resolve('fast'), vi.fn());
		slow.reject(refusal(404));
		await first;
		expect([loader.problem, loader.final]).toEqual([null, false]);
	});
});
