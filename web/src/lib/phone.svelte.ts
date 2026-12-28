/**
 * Whether the window is as narrow as a phone: below Tailwind's `sm` (40rem). Master data take
 * their phone layout there: rows that open the editor as a whole, editors on the full screen,
 * pickers as bottom sheets.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
import { ScreenQuery } from '#lib/screen-query.svelte.ts';

export const PHONE_QUERY = '(width < 40rem)';

export const phone = new ScreenQuery(PHONE_QUERY);

/** Whether the window is as low as a phone held sideways (`low:` in the classes), and as wide as
 * one at most. */
export const LOW_QUERY = '(height < 30rem) and (width < 64rem)';

export const low = new ScreenQuery(LOW_QUERY);

/** Whether a dialog with a form takes the frame of a phone, the whole screen under one bar
 * (`FormDialog`, `EditorShell`): on a phone in either hand. Beside a head and a foot that stay, a
 * low window has next to no room for the fields. */
export const phoneFrame = {
	get current(): boolean {
		return phone.current || low.current;
	}
};
