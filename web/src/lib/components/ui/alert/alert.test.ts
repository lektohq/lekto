import { render, screen } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import Alert from './alert.svelte';

describe('Alert', () => {
	it.each([
		['caution', 'alert'],
		['warning', 'alert'],
		['note', 'note'],
		['tip', 'note'],
		['default', 'note']
	] as const)('of the variant %s is read out as %s', (variant, role) => {
		render(Alert, { variant });
		expect(screen.getByRole(role)).toBeTruthy();
	});

	it.each(['caution', 'warning', 'note', 'tip'] as const)(
		'of the variant %s has a sign beside its colour',
		(variant) => {
			const { container } = render(Alert, { variant });
			expect(container.querySelector('svg')).not.toBeNull();
		}
	);

	it('takes the role of one that changes', () => {
		render(Alert, { variant: 'warning', role: 'status' });
		expect(screen.getByRole('status')).toBeTruthy();
	});
});
