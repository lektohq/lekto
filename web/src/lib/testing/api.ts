/**
 * A fake of the REST API for tests: JSON answers, a router by `METHOD /path`, the calls made.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests.md`.
 */
import { vi } from 'vitest';
import { ApiError } from '#lib/api/problem.ts';
import type { components } from '#lib/api/schema.ts';
import { serverDay } from '#lib/server-day.svelte.ts';

type Schemas = components['schemas'];
type Problem = Schemas['Problem'];
type ReasonCode = Schemas['ReasonCode'];

/** A JSON answer; from 400 on a problem (`application/problem+json`), as the API sends it. */
export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: {
			'content-type': status < 400 ? 'application/json' : 'application/problem+json',
			...headers
		}
	});
}

/** The titles the API gives its problems (`PROBLEMS` in `adapters/inbound/problems.py`). */
const TITLES: Record<number, string> = {
	400: 'Bad Request',
	401: 'Unauthorized',
	403: 'Forbidden',
	404: 'Not Found',
	405: 'Method Not Allowed',
	409: 'Conflict',
	413: 'Content Too Large',
	415: 'Unsupported Media Type',
	422: 'Unprocessable Content',
	429: 'Too Many Requests',
	500: 'Internal Server Error',
	501: 'Not Implemented',
	502: 'Bad Gateway',
	503: 'Service Unavailable'
};

/** One part of a request that does not fit (a 422 of the request): its place, its code. */
export type InputError = {
	field: string;
	code: ReasonCode;
	params?: Record<string, unknown>;
	message?: string;
};

/** What a problem says beyond its status, as the API fills it. */
export type ProblemParts = {
	/** The English text; without one, the title (as an `HTTPException` of the API has it); null
	 * for none at all. */
	detail?: string | null;
	/** The reason of an error of the core, which the UI translates. */
	code?: ReasonCode;
	params?: Record<string, unknown>;
	/** A request that does not fit: each part with its reason; `detail` joins their texts. */
	errors?: InputError[];
} & Partial<
	Pick<
		Problem,
		| 'existing_document_id'
		| 'space_id'
		| 'open_fields'
		| 'blocking_spaces'
		| 'second_factor_required'
	>
>;

/**
 * A problem as the API builds it (`problems.py`): its title by the status, the English
 * `detail`, `reason` with code and parameters for an error of the core, `errors` for a request
 * that does not fit. What it does not say is null, as the type has it.
 */
export function problemOf(status: number, parts: ProblemParts = {}): Problem {
	const { detail, code, params = {}, errors, ...extra } = parts;
	const inputs = errors?.map(({ field, code, params = {}, message = code }) => ({
		field,
		message,
		reason: { code, params }
	}));
	return {
		type: 'about:blank',
		title: TITLES[status] ?? String(status),
		status,
		detail:
			detail === undefined
				? (inputs?.map((each) => `${each.field}: ${each.message}`).join('; ') ??
					TITLES[status] ??
					null)
				: detail,
		existing_document_id: null,
		space_id: null,
		open_fields: null,
		blocking_spaces: null,
		second_factor_required: null,
		reason: code === undefined ? null : { code, params },
		errors: inputs ?? null,
		...extra
	};
}

/** The answer with a problem, as the API sends it: what is null left out. */
export function problem(
	status: number,
	parts: ProblemParts = {},
	headers: Record<string, string> = {}
): Response {
	const sent = Object.fromEntries(
		Object.entries(problemOf(status, parts)).filter(([, value]) => value !== null)
	);
	return json(sent, status, headers);
}

/** An answer without a body (204), as the API gives one to a change that returns nothing. */
export function noContent(): Response {
	return new Response(null, { status: 204 });
}

/** A PDF as the API sends a document's file. */
export function pdf(): Response {
	return new Response(new Uint8Array([37, 80, 68, 70]), {
		headers: { 'content-type': 'application/pdf' }
	});
}

/** The worker of PDF.js, which `PdfViewer` loads with it, where a test puts `worker.js` in the
 * place of its address. */
export const pdfWorker: Routes = { 'GET /worker.js': () => new Response('') };

/** What the API answers for something that is not there, or not for the caller (`NotFoundError`
 * of the core): `kind` as the core names it (`document`, `document type`, `mailbox`). */
export function notFound(kind: string, id: string): Response {
	return problem(404, missingParts(kind, id));
}
const missingParts = (kind: string, id: string): ProblemParts => ({
	detail: `${kind} ${id} not found`,
	code: 'not_found',
	params: { kind, id }
});

/** What the client throws for a problem of the API (`problemOf`). */
export function refusal(status: number, parts: ProblemParts = {}): ApiError {
	return new ApiError(status, problemOf(status, parts), null);
}

/** What the client throws for `notFound`. */
export const missing = (kind: string, id: string): ApiError => refusal(404, missingParts(kind, id));

type Answer = unknown | Response | Promise<unknown | Response>;
/** The answer of a fake API to one request: JSON of what it returns, or its response. */
export type Route = (request: Request, url: URL) => Answer;
/** The routes of a fake API, by `METHOD /path`. */
export type Routes = Record<string, Route>;

/** A request a test reads back: method, path, its JSON body (null without one). */
export type Sent = { method: string; path: string; body: unknown };

/** `routes`, each request kept in `sent` before it is answered. */
export function recording(routes: Routes, sent: Sent[]): Routes {
	return Object.fromEntries(
		Object.entries(routes).map(([key, route]) => [
			key,
			async (request: Request, url: URL) => {
				const body = await request
					.clone()
					.json()
					.catch(() => null);
				sent.push({ method: request.method, path: url.pathname, body });
				return route(request, url);
			}
		])
	);
}

/** The lists of master data a page reads (`loadLookup`, `loadRuleLookup`), by their path. */
type MasterData =
	| 'contacts'
	| 'document-types'
	| 'tags'
	| 'fields'
	| 'spaces'
	| 'intake-spaces'
	| 'users'
	| 'webhooks'
	| 'mailboxes'
	| 'intake-folders';

/**
 * The routes of the master data a page reads, each list empty unless given
 * (`fakeApi({ ...masterData({ tags: [tag] }), … })`).
 */
export function masterData(given: Partial<Record<MasterData, unknown[]>> = {}): Routes {
	const lists: MasterData[] = [
		'contacts',
		'document-types',
		'tags',
		'fields',
		'spaces',
		'intake-spaces',
		'users',
		'webhooks',
		'mailboxes',
		'intake-folders'
	];
	return Object.fromEntries(lists.map((list) => [`GET /api/v1/${list}`, () => given[list] ?? []]));
}

/** The route that says when the rules by date run: at `time` in the server's zone
 * (`tests/setup.ts`). */
export function ruleDates(time = '06:00'): Routes {
	return { 'GET /api/v1/rules/dates': () => ({ time, time_zone: serverDay.zone }) };
}

/** The requests a fake answered without a route, since `tests/setup.ts` last asked. */
const unrouted: string[] = [];

/** The requests a fake answered without a route since the last call; `tests/setup.ts` fails
 * the test that made one. */
export function takeUnrouted(): string[] {
	return unrouted.splice(0);
}

/** Whether an admin is signed in. The session is read here only: `tests/setup.ts` loads this file
 * before a test mocks what the session reads. */
async function byAdmin(): Promise<boolean> {
	const { session } = await import('#lib/session.svelte.ts');
	return session.isAdmin;
}

/**
 * A fetch that answers by `METHOD /path` (`GET /api/v1/inbox`): JSON of what the route returns,
 * or its response. Without a route `otherwise` answers, if given; else nothing does: the
 * request gets a 501 and fails the test (`tests/setup.ts`). `all_users` is for admins at every
 * route, as the API has it: anyone else gets a 403. Stub it with `vi.stubGlobal('fetch', …)`.
 */
export function fakeApi(routes: Routes = {}, otherwise?: Route) {
	return vi.fn(async (request: Request) => {
		const url = new URL(request.url);
		const route = routes[`${request.method} ${url.pathname}`] ?? otherwise;
		if (!route) {
			unrouted.push(`${request.method} ${url.pathname}`);
			return problem(501, {
				detail: `the fake has no route for ${request.method} ${url.pathname}`
			});
		}
		if (url.searchParams.get('all_users') === 'true' && !(await byAdmin())) {
			return problem(403, { detail: 'only admins see what all users have' });
		}
		// A copy: the body of the request itself stays to be read by the test (`sentTo`).
		const answer = await route(request.clone(), url);
		return answer instanceof Response ? answer : json(answer);
	});
}

/** A route that fails as a network does: `fetch` throws. */
export const offline: Route = () => {
	throw new TypeError('Failed to fetch');
};

/** A route that never answers: what asks it is still waiting when the test ends. */
export const noAnswer: Route = () => new Promise(() => {});

/** A route whose answers wait for the test, to let an earlier one come last: `answer` gives the
 * request `nth` (0 the first) its own; `asked` counts the requests so far. */
export function held() {
	const waiting: ((answer: unknown) => void)[] = [];
	return {
		route: (): Promise<unknown> => new Promise((resolve) => waiting.push(resolve)),
		answer: (answer?: unknown, nth = 0): void => waiting[nth](answer),
		get asked(): number {
			return waiting.length;
		}
	};
}

/** A route that answers each request with the next of `routes`, and every later one with the
 * last. */
export function inTurn(...routes: Route[]): Route {
	let asked = 0;
	return (request, url) => routes[Math.min(asked++, routes.length - 1)](request, url);
}

/** From now on `api` answers no GET, as while a list loads: what stands meanwhile stays. The
 * paths `still` are answered: what saving reads itself. */
export function holdReads(api: ReturnType<typeof fakeApi>, ...still: string[]): void {
	const answer = api.getMockImplementation()!;
	api.mockImplementation((request) =>
		request.method === 'GET' && !still.includes(new URL(request.url).pathname)
			? new Promise<Response>(() => {})
			: answer(request)
	);
}

/** The JSON body of the last request a fake API received at `METHOD /path`; a test that finds
 * none fails with what was asked instead. */
export async function sentTo(api: ReturnType<typeof fakeApi>, endpoint: string) {
	const request = api.mock.calls
		.map(([sent]) => sent)
		.findLast((sent) => `${sent.method} ${new URL(sent.url).pathname}` === endpoint);
	if (!request) throw new Error(`no ${endpoint} among: ${calls(api).join(', ') || 'no request'}`);
	return request.clone().json();
}

/** The requests a fake API received, as `METHOD /path?query`. */
export function calls(api: ReturnType<typeof fakeApi>): string[] {
	return api.mock.calls.map(([request]) => {
		const url = new URL(request.url);
		return `${request.method} ${url.pathname}${url.search}`;
	});
}
