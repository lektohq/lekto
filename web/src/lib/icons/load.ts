/**
 * Loading an icon by its name: one offered first from the small map (`curated-modules.ts`), any
 * other from the map of every Lucide icon (`lucide.ts`), which is then loaded once. Pages with
 * chips and type icons so carry the small map only.
 */
import type { Component } from 'svelte';
import { curatedModule } from '#lib/icons/curated-modules.ts';
import { currentName } from '#lib/icons/renamed.ts';

const loaded = new Map<string, Promise<Component | null>>();

/** The icon named `name`, loaded once; null for a name Lucide does not have. A load that
 * failed (the network) is not kept: the next asks again. */
export function loadIcon(name: string): Promise<Component | null> {
	let found = loaded.get(name);
	if (!found) {
		const failed = () => {
			loaded.delete(name);
			return null;
		};
		const curated = curatedModule(currentName(name));
		found = curated
			? curated().then((module) => module.default, failed)
			: import('#lib/icons/lucide.ts').then((index) => {
					const module = index.lucideModule(name);
					return module ? module().then((icon) => icon.default, failed) : null;
				}, failed);
		loaded.set(name, found);
	}
	return found;
}
