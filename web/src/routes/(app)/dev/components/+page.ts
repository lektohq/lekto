import { error } from '@sveltejs/kit';
import { dev } from '$app/env';

// A showcase of the building blocks, for development only; a build with
// `VITE_LEKTO_STYLEGUIDE=1` (the CI's for `tests/e2e/visual.spec.ts`) has it too.
export function load() {
	if (!dev && import.meta.env.VITE_LEKTO_STYLEGUIDE !== '1') error(404);
}
