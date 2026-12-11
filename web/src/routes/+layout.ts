// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.

import { goto } from '$app/navigation';
import { forgetFilterValues } from '#lib/listing.ts';
import { home, loginHref } from '#lib/navigation.ts';
import { connectSession } from '#lib/session.svelte.ts';

// A single-page app: no server rendering, no prerendering.
export const ssr = false;
export const prerender = false;

connectSession({
	// An expired session anywhere leads to the sign-in page, returning here afterwards.
	unauthorized: () => {
		forgetFilterValues();
		const here = window.location.pathname + window.location.search;
		void goto(loginHref(here), { replace: true });
	},
	// Someone else signed in in another tab: the app loads anew at its start.
	replaced: () => {
		forgetFilterValues();
		window.location.assign(home());
	}
});
