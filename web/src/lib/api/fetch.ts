/**
 * The `fetch` of the API client: cookies of this site, the CSRF header on every change, one
 * retry when the CSRF token went stale, hooks for an expired sign-in and a right the user does
 * not hold, and an error for a page that is no answer of the API.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */

import { BASE_API } from '#lib/api/base.ts';
import { ForeignAnswer } from '#lib/api/problem.ts';
import type { components } from '#lib/api/schema.ts';

type ReasonCode = components['schemas']['ReasonCode'];

export const CSRF_HEADER = 'X-CSRF-Token';
const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);
// Answers 401 here are part of signing in or out, not an expired session to report.
const SIGN_IN_PATHS = ['login', 'me', 'logout'].map((path) => `${BASE_API}/auth/${path}`);

export interface SessionHooks {
	/** The CSRF token of the current session, if any. */
	csrfToken(): string | null;
	/**
	 * Fetch the session's CSRF token anew (after a 403 for a stale one); null if there is none or
	 * the session now belongs to someone else (the change is then not repeated).
	 */
	refreshCsrfToken(): Promise<string | null>;
	/** The session ended or never existed: sign in again. */
	unauthorized(): void;
	/** The user does not hold the right of a call: what the app knows of their rights may be
	 * old. */
	rightRefused(): void;
}

let hooks: SessionHooks | null = null;

export function setSessionHooks(value: SessionHooks | null): void {
	hooks = value;
}

export function isChange(method: string): boolean {
	return !SAFE_METHODS.has(method.toUpperCase());
}

function isSignIn(url: string): boolean {
	const path = new URL(url, 'http://lekto').pathname;
	return SIGN_IN_PATHS.includes(path);
}

/** The reason the API gives for a change without the session's current token. */
const CSRF_MISSING: ReasonCode = 'csrf_missing';
/** The reasons for a call only a role's right or an admin may make. */
const RIGHT_REFUSED: ReadonlySet<unknown> = new Set<ReasonCode>(['right_missing', 'admins_only']);

/** The code of the reason why the API refused a call (403), if it gives one
 * (.knowledge/architecture/reasons-with-codes.md). */
async function refusalOf(response: Response): Promise<unknown> {
	if (response.status !== 403) return undefined;
	try {
		const body = (await response.clone().json()) as { reason?: { code?: unknown } | null } | null;
		return body?.reason?.code;
	} catch {
		return undefined;
	}
}

function sameOrigin(url: string): boolean {
	return typeof location === 'undefined' || new URL(url).origin === location.origin;
}

function withCsrf(request: Request, token: string | null): Request {
	// The token belongs to this site only.
	if (!token || !isChange(request.method) || !sameOrigin(request.url)) return request;
	const headers = new Headers(request.headers);
	headers.set(CSRF_HEADER, token);
	return new Request(request, { headers });
}

export async function apiFetch(input: Request): Promise<Response> {
	const request = new Request(input, { credentials: 'same-origin' });
	// A copy for the retry.
	const retry = isChange(request.method) ? request.clone() : null;
	let response = await fetch(withCsrf(request, hooks?.csrfToken() ?? null));
	let refusal = await refusalOf(response);
	if (retry && hooks && refusal === CSRF_MISSING) {
		const token = await hooks.refreshCsrfToken();
		if (token) {
			response = await fetch(withCsrf(retry, token));
			refusal = await refusalOf(response);
		}
	}
	if (RIGHT_REFUSED.has(refusal)) hooks?.rightRefused();
	if (response.status === 401 && !isSignIn(request.url)) hooks?.unauthorized();
	if (response.ok && response.headers.get('content-type')?.includes('html'))
		throw new ForeignAnswer();
	return response;
}
