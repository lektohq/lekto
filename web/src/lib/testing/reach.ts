/**
 * "Include all users" (`lib/scope.svelte.ts`) as the pages follow it: `followsReach`. Which
 * requests can cover all users says the API itself (`web/openapi.json`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
 */
import { expect, onTestFinished } from 'vitest';
import { scope } from '#lib/scope.svelte.ts';
import { takesReach } from './answers.ts';
import { calls, type fakeApi } from './api.ts';
import { settled } from './time.ts';

/** The counter in the navigation: the shell asks for it anew (`AppShell.test.ts`), not the page. */
const COUNTER = '/api/v1/inbox/summary';

/** `asked` without their queries, each once, sorted. */
const paths = (asked: string[]) => [...new Set(asked.map((call) => call.split('?')[0]))].toSorted();

/**
 * Holds a page an admin has open to the switch: what can cover all users it asks for the caller
 * alone as it opens, all of it anew for everyone once the switch is on, and for the caller again
 * once it is off. `ready` waits for what the page shows then, where that brings further requests.
 */
export async function followsReach(
	api: ReturnType<typeof fakeApi>,
	ready: () => Promise<unknown> = async () => {}
): Promise<void> {
	onTestFinished(() => scope.set(false));
	let known = 0;
	/** What the page asked for since the last time, by whom it can cover. */
	const asked = async () => {
		await ready();
		for (let before = -1; before !== api.mock.calls.length;) {
			before = api.mock.calls.length;
			await settled(api);
		}
		const found = calls(api)
			.slice(known)
			.filter((call) => {
				const [method, address] = call.split(' ');
				const url = new URL(address, 'http://lekto');
				return url.pathname !== COUNTER && takesReach(method, url);
			});
		known = api.mock.calls.length;
		const all = found.filter((call) => call.includes('all_users=true'));
		return { all, own: found.filter((call) => !all.includes(call)) };
	};
	const opened = await asked();
	expect(opened.all).toEqual([]);
	expect(opened.own).not.toEqual([]);
	scope.set(true);
	const everyone = await asked();
	expect(everyone.own).toEqual([]);
	expect(paths(everyone.all)).toEqual(paths(opened.own));
	scope.set(false);
	const back = await asked();
	expect(back.all).toEqual([]);
	expect(paths(back.own)).toEqual(paths(opened.own));
}
