// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-pages.md`.

import type { ShownPage } from '#lib/document-view.ts';
import { sideways } from '#lib/page-edit.ts';
import type { PageSize } from '#lib/viewer/zoom.ts';

/** An image is as wide as its page: 100 % is A4's width; its height once it is loaded. */
const WIDTH = 793;

/** How large pages shown as images stand in a page viewer. */
export class ImagePages {
	readonly #pages: () => readonly ShownPage[];
	/** Each page's height to its width, unturned. */
	readonly #aspects = $state<Record<number, number>>({});
	/** Each page's size at 100 %, in CSS pixels, turned as it is to be. */
	readonly sizes: readonly PageSize[] = $derived.by(() =>
		this.#pages().map((page, index) => {
			const aspect = this.aspect(index + 1);
			return { width: WIDTH, height: WIDTH * (sideways(page.turn) ? 1 / aspect : aspect) };
		})
	);

	constructor(pages: () => readonly ShownPage[]) {
		this.#pages = pages;
	}

	/** The page's height to its width, unturned: A4's until its image is loaded. */
	aspect(number: number): number {
		return this.#aspects[number] ?? Math.SQRT2;
	}

	/** The page to show in place `number`, once its image is loaded. */
	loaded(number: number): ShownPage | undefined {
		return this.#aspects[number] === undefined ? undefined : this.#pages()[number - 1];
	}

	/** The page to show in place `number`. */
	page(number: number): ShownPage | undefined {
		return this.#pages()[number - 1];
	}

	/** The page's image is loaded, this large. */
	measured(number: number, width: number, height: number): void {
		this.#aspects[number] = height / width;
	}
}
