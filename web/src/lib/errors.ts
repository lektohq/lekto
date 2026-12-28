// Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
import { toast } from 'svelte-sonner';
import { fieldKey } from '#lib/check-fields.ts';
import { formatNumber } from '#lib/i18n.ts';
import { ApiError, ForeignAnswer } from '#lib/api/problem.ts';
import { m } from '#lib/paraglide/messages.js';
import { type Reason, reasonsText, reasonText } from '#lib/reasons.ts';
import { reloadApp } from '#lib/unsaved.svelte.ts';

/** A refusal the API reported within an answer of 200 (one decision of several): its reason. */
export class ReasonError extends Error {
	constructor(readonly reason: Reason) {
		super(reason.code);
	}
}

/** A form sent with fields still to fill or fix: it stays open with them marked, and says so
 * (web/DESIGN.md, "Saving and leaving"); its button stays active. */
export class FormIncomplete extends Error {
	constructor() {
		super('form incomplete');
	}
}

/** A file of the app that is gone: Lekto was updated since this tab loaded it
 * (`lib/app-part.ts`). Only loading the app anew helps. */
export class PartGone extends Error {
	constructor() {
		super('part of an older version');
	}
}

/** A text the browser did not put on the clipboard: it does so only over HTTPS, and may refuse
 * (`lib/clipboard.ts`). The dialog that shows the text stays open and says so. */
export class NotCopied extends Error {
	constructor() {
		super('not copied');
	}
}

/** A text for the user about a failed call: the problem's reason in the user's language where
 * the API gave one with a code this UI knows, else the detail as the API wrote it. */
export function describeError(error: unknown): string {
	if (error instanceof ApiError) {
		if (error.status === 429) {
			if (error.retryAfter === null) return m.error_too_many_later();
			return error.retryAfter === 1
				? m.error_too_many_one()
				: m.error_too_many({ count: formatNumber(error.retryAfter) });
		}
		if (isGatewayError(error)) return m.error_network();
		const problem = error.problem;
		// Without a problem the limit is that of a proxy in front of Lekto.
		if (error.status === 413 && problem === null) return m.error_too_large();
		// A refused input (422) carries its reasons by field, none of its own: the reasons in the
		// user's language, each once, in place of the validation's English sentence.
		const parts =
			error.status === 422 && !problem?.reason
				? [
						...new Map(
							(problem?.errors ?? []).map((part) => [JSON.stringify(part.reason), part.reason])
						).values()
					]
				: [];
		const detail = problem?.reason
			? reasonsText([problem.reason], problem.detail)
			: parts.length > 0
				? reasonsText(parts, problem?.detail)
				: (problem?.detail ?? null);
		if (error.status === 403)
			return detail ? `${m.error_forbidden()} ${detail}` : m.error_forbidden();
		return detail ?? error.problem?.title ?? m.error_unexpected({ status: error.status });
	}
	if (error instanceof FormIncomplete) return m.form_invalid();
	if (error instanceof PartGone) return m.part_gone();
	if (error instanceof ForeignAnswer) return m.answer_not_lekto();
	if (error instanceof NotCopied) return m.copy_failed();
	if (error instanceof ReasonError) return reasonText(error.reason);
	// fetch rejects with a TypeError when the server cannot be reached; any other TypeError is
	// a fault in the code and no sign of the network.
	if (isNetworkError(error)) return m.error_network();
	return m.error_fault();
}

/** What a page says when it could not load what its address names, and whether trying again
 * could change it. */
export interface LoadFailure {
	text: string;
	final: boolean;
}

/**
 * Why a detail page could not load (web/DESIGN.md, "States"). The thing is not there or not the
 * caller's to see (404), or the address holds no id the API can read (422): `missing` says so in
 * the page's own words. The caller may not (403): the API's reason. These come without a retry.
 */
export function describeLoad(error: unknown, missing: () => string): LoadFailure {
	if (error instanceof ApiError) {
		if (error.status === 404 || error.status === 422) return { text: missing(), final: true };
		if (error.status === 403) return { text: describeError(error), final: true };
	}
	return { text: describeError(error), final: false };
}

/** Whether a call failed because no answer came at all (no connection, the server down):
 * `fetch` rejects with a TypeError then, worded by each browser its own way, and so does the
 * import of a page's module that does not arrive (a page opened while the server restarts):
 * Chromium's words hold "fetch", Firefox's and Safari's not. */
export function isNetworkError(error: unknown): boolean {
	return (
		error instanceof TypeError &&
		/fetch|network|load failed|loading dynamically imported module|importing a module script failed/i.test(
			error.message
		)
	);
}

/** Whether the answer came from a proxy in front of a Lekto that is not there (it restarts
 * after an update), not from Lekto: a 5xx without the API's problem details. Lekto's own
 * failure always carries them (a 500 as much as a 503 for a search that is missing), a proxy's
 * is text or nothing (502, 503, 504, and Traefik's plain 500 while its service is empty). To
 * the person that is the same as no answer: the server cannot be reached. */
export function isGatewayError(error: unknown): boolean {
	return error instanceof ApiError && error.status >= 500 && error.problem === null;
}

/** Whether `problem` (the text of `describeError`) says that the server cannot be reached: what
 * shows it then asks again by itself (`LoadProblem`). */
export function saysUnreachable(problem: string): boolean {
	return problem === m.error_network();
}

/** Whether `problem` (the text of `describeError`) is one only loading the app anew helps with (this
 * tab runs an older version, or a proxy answers in place of Lekto): what shows it offers that, not
 * to ask again (`LoadProblem`). */
export function saysReload(problem: string): boolean {
	return problem === m.part_gone() || problem === m.answer_not_lekto();
}

/** Whether a failed call may succeed when asked again: no answer at all, or a failure of the
 * server itself (5xx: it restarts, a proxy answers for it); not what the API refuses (403, 404,
 * 422). Who follows something that runs asks on after the first, and stops at the second. */
export function isPassing(error: unknown): boolean {
	return isNetworkError(error) || (error instanceof ApiError && error.status >= 500);
}

/** Show a failed call as a toast, with the way out where only loading the app anew helps. */
export function reportError(error: unknown): void {
	const text = describeError(error);
	if (!saysReload(text)) toast.error(text);
	else {
		const onClick = () => void reloadApp();
		toast.error(text, { action: { label: m.app_update_reload(), onClick } });
	}
}

/** The name of a field in a form from the one the API gives it: `fields.<id>` is `field:<id>`,
 * and what is confirmed with a document stands in `changes`. */
const nameOf = (field: string) =>
	field.replace(/^changes\./, '').replace(/^fields\./, fieldKey(''));

/**
 * The messages of a 422 by field (`fields.<id>` of the API as `field:<id>`): each part's reason
 * in the user's language (`errors` of the problem), or, from an API without them, the details
 * as it writes them (`field: message; field: message`); anything else stays out of the result.
 */
export function fieldErrors(error: unknown): Record<string, string> {
	const found: Record<string, string> = {};
	if (!(error instanceof ApiError) || error.status !== 422) return found;
	const parts = error.problem?.errors;
	if (parts?.length) {
		for (const part of parts) {
			found[nameOf(part.field)] = reasonsText([part.reason], part.message) ?? part.message;
		}
		return found;
	}
	for (const part of (error.problem?.detail ?? '').split('; ')) {
		const match = /^([\w-]+(?:\.[\w-]+)*): (.+)$/.exec(part);
		if (match) found[nameOf(match[1])] = match[2];
	}
	return found;
}

/**
 * What a form shows of a failed call: at the fields that show their own error (`shows`, by the
 * names of `fieldErrors`) what they say, and in a line of its own whatever no field shows, a
 * field there by its `label`. Null for no such line.
 */
export function formErrors(
	error: unknown,
	shows: (field: string) => boolean,
	label: (field: string) => string = (field) => field
): { fields: Record<string, string>; line: string | null } {
	const all = Object.entries(fieldErrors(error));
	const others = all.filter(([field]) => !shows(field));
	const line = others.map(([field, text]) =>
		m.error_at_field({ field: label(field), error: text })
	);
	return {
		fields: Object.fromEntries(all.filter(([field]) => shows(field))),
		line: all.length === 0 ? describeError(error) : line.join(' ') || null
	};
}
