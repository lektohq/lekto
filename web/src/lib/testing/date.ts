import { fireEvent } from '@testing-library/svelte';

/** Types part of a date into a `DateInput` (its stand-in, `FakeDateInput`): the day and the
 * month, not the year. */
export async function typePartially(field: HTMLElement): Promise<void> {
	field.dataset.partial = '';
	await fireEvent.input(field, { target: { value: '' } });
	delete field.dataset.partial;
}
