// Why it is built so: `.knowledge/architecture/lekto-reasons-web-app.md`.

import { updated } from '$app/state';
import { isNetworkError, PartGone } from '#lib/errors.ts';

/**
 * Load a part of the app where it is first wanted (`() => import('…')`). The names of the app's
 * files carry its version: a tab from before an update asks for one that is gone, and no retry
 * finds it (`PartGone`). Any other failure is as it was.
 */
export async function loadPart<T>(load: () => Promise<T>): Promise<T> {
	try {
		return await load();
	} catch (error) {
		throw isNetworkError(error) && (await updated.check()) ? new PartGone() : error;
	}
}
