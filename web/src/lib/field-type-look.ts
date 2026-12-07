/**
 * The look of a field's data type: its icon and its colour of the tags' palette (`colors.ts`,
 * the tokens `--tag-<name>` of `app.css`) as classes, the same wherever it marks the type (the
 * tile of a field's row, the filter of the Felder tab). The classes stand whole, so Tailwind
 * finds them.
 */
import Banknote from '@lucide/svelte/icons/banknote';
import Calendar from '@lucide/svelte/icons/calendar';
import CalendarRange from '@lucide/svelte/icons/calendar-range';
import Hash from '@lucide/svelte/icons/hash';
import Link from '@lucide/svelte/icons/link';
import List from '@lucide/svelte/icons/list';
import ToggleRight from '@lucide/svelte/icons/toggle-right';
import Type from '@lucide/svelte/icons/type';
import type { FieldType } from '#lib/fields.ts';

export interface FieldTypeLook {
	icon: typeof Hash;
	/** Ground and writing of the type's palette colour. */
	tone: string;
}

export const FIELD_TYPE_LOOK: Record<FieldType, FieldTypeLook> = {
	text: { icon: Type, tone: 'bg-(--tag-gray) text-(--tag-gray-foreground)' },
	number: { icon: Hash, tone: 'bg-(--tag-blue) text-(--tag-blue-foreground)' },
	amount: { icon: Banknote, tone: 'bg-(--tag-green) text-(--tag-green-foreground)' },
	date: { icon: Calendar, tone: 'bg-(--tag-amber) text-(--tag-amber-foreground)' },
	boolean: { icon: ToggleRight, tone: 'bg-(--tag-sky) text-(--tag-sky-foreground)' },
	choice: { icon: List, tone: 'bg-(--tag-violet) text-(--tag-violet-foreground)' },
	link: { icon: Link, tone: 'bg-(--tag-fuchsia) text-(--tag-fuchsia-foreground)' },
	period: { icon: CalendarRange, tone: 'bg-(--tag-orange) text-(--tag-orange-foreground)' }
};
