/**
 * Signing in for a mailbox at its provider (OAuth 2.0): the browser leaves for the provider's
 * page and comes back to the tab of the intake channels, which says how it went.
 */
import { api } from '#lib/api/client.ts';
import { unwrap } from '#lib/api/call.ts';
import { httpUrl } from '#lib/http-url.ts';
import { m } from '#lib/paraglide/messages.js';
import { unsaved } from '#lib/unsaved.svelte.ts';
import { own } from '#lib/utils.ts';

const TEXTS: Record<string, () => string> = {
	denied: m.mail_sign_in_error_denied,
	failed: m.mail_sign_in_error_failed,
	client: m.mail_sign_in_error_client,
	not_lasting: m.mail_sign_in_error_not_lasting,
	provider: m.mail_sign_in_error_provider
};

/**
 * The text for the `error` code the API puts in the address when the sign-in fails
 * (`/mailboxes/oauth/callback`); null for no or an unknown code.
 */
export function mailSignInError(code: string | null | undefined): string | null {
	return own(TEXTS, code ?? '')?.() ?? null;
}

/** Send the browser to the provider of the stored mailbox; what its dialog holds is stored by
 * then, so nothing asks. Nobody goes who went on while the address was asked for (`still`);
 * resolves to whether the browser leaves. */
export async function signInAtProvider(id: string, still: () => boolean): Promise<boolean> {
	const { authorization_url } = await unwrap(
		api.POST('/api/v1/mailboxes/{id}/oauth/sign-in', { params: { path: { id } } })
	);
	// Only a web address: the browser is never sent to another scheme from an answer.
	const target = httpUrl(authorization_url, location.origin);
	if (!target) throw new Error(m.mail_sign_in_bad_url());
	if (!still()) return false;
	void unsaved.pass(() => window.location.assign(target));
	return true;
}
