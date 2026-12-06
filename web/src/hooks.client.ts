import type { HandleClientError } from '@sveltejs/kit/hooks';
import { ApiError } from '#lib/api/problem.ts';
import { describeError, isGatewayError, isNetworkError } from '#lib/errors.ts';

// An error while a page loads (API unreachable, 503): the error page shows it in the user's
// language and with the API's detail, not SvelteKit's "Internal Error". Without an answer at
// all it may be offline (web/DESIGN.md, "App"). Without an answer of Lekto, the device online
// (the server restarts, a proxy answers for it), the error page asks again by itself.
// A fault in the code (neither an answer of the API nor a missing connection) also goes to the
// console with its stack.
//
// Why it is built so: `.knowledge/closed/layout-spec-error-page.md`.
export const handleError: HandleClientError = ({ kind, error }) => {
	if (kind === 'unknown' && !(error instanceof ApiError) && !isNetworkError(error)) {
		console.error(error);
	}
	return {
		message: describeError(error),
		offline: isNetworkError(error),
		unreachable: isNetworkError(error) || isGatewayError(error)
	};
};
