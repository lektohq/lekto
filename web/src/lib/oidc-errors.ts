import { m } from '#lib/paraglide/messages.js';
import { own } from '#lib/utils.ts';

const TEXTS: Record<string, () => string> = {
	denied: m.oidc_error_denied,
	failed: m.oidc_error_failed,
	conflict: m.oidc_error_conflict,
	provider: m.oidc_error_provider
};

/**
 * The text for the `error` code the API puts in the address when the sign-in or link at the
 * identity provider fails (`/auth/oidc/callback`); null for no or an unknown code.
 */
export function oidcErrorMessage(code: string | null | undefined): string | null {
	return own(TEXTS, code ?? '')?.() ?? null;
}
