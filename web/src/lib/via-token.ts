/**
 * A decision through an API token names the token after the person (DESIGN.md, Names of
 * people): "John über Token „Claude“". The API sends the token's name as it was then.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.
 */
import { m } from '#lib/paraglide/messages.js';

/** `name` with the API token the person acted through, if any. */
export function viaToken(name: string, token: string | null | undefined): string {
	return token ? m.by_token({ name, token }) : name;
}
