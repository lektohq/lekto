// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.

import { goto } from '$app/navigation';
import { forgetFilterValues } from '#lib/listing.ts';
import { home, loginHref } from '#lib/navigation.ts';
import { connectSession } from '#lib/session.svelte.ts';
import { unsaved } from '#lib/unsaved.svelte.ts';

// A single-page app: no server rendering, no prerendering.
export const ssr = false;
export const prerender = false;

connectSession({
	// An expired session anywhere leads to the sign-in page, returning here afterwards. Neither
	// this nor the next asks about what is unsaved: without the session it cannot be saved, and
	// the page would stay in sight.
	unauthorized: () => {
		forgetFilterValues();
		const here = window.location.pathname + window.location.search;
		void unsaved.pass(() => goto(loginHref(here), { replace: true }));
	},
	// Someone else signed in in another tab: the app loads anew at its start, in place of the page
	// shown, which the browser would else bring back as it was.
	replaced: () => {
		forgetFilterValues();
		void unsaved.pass(() => window.location.replace(home()));
	}
});
