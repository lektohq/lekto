/** What a person reads of the colours of the palette (`colors.ts`). */
import type { PaletteColor } from '#lib/colors.ts';
import { m } from '#lib/paraglide/messages.js';

export const COLOR_LABELS: Record<PaletteColor, () => string> = {
	gray: m.color_gray,
	red: m.color_red,
	orange: m.color_orange,
	amber: m.color_amber,
	lime: m.color_lime,
	green: m.color_green,
	teal: m.color_teal,
	sky: m.color_sky,
	blue: m.color_blue,
	violet: m.color_violet,
	fuchsia: m.color_fuchsia,
	pink: m.color_pink
};
