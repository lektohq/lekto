/**
 * Class merging that knows the type scale of web/DESIGN.md: `text-meta`, `text-md`, `text-title`
 * and the other steps defined in `app.css` are font sizes.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import { extendTailwindMerge } from 'tailwind-merge';
import { createTV } from 'tailwind-variants/lite';

/** The steps of the type scale beyond Tailwind's own (`--text-*` in `app.css`). */
export const TEXT_STEPS = ['nano', 'micro', 'meta', 'field', 'md', 'figure', 'title'];

/** The widths of a border beyond Tailwind's own (`@utility border-*` in `app.css`): `border-dot`
 * is the edge of a small mark. */
export const BORDER_WIDTHS = ['dot'];

export const twMerge = extendTailwindMerge({
	extend: {
		theme: { text: TEXT_STEPS },
		classGroups: { 'border-w': [{ border: BORDER_WIDTHS }] }
	}
});
/** Variants of classes, merged by the same rules. */
export const tv = createTV({ twMerge });
