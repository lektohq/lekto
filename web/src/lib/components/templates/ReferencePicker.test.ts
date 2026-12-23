import { render, screen } from '@testing-library/svelte';
import { describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import ReferencePicker from './ReferencePicker.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));

describe('ReferencePicker', () => {
	const trigger = () => screen.getByRole('button', { name: m.template_reference_choose() });

	it('names its trigger as the caller asks', () => {
		render(ReferencePicker, { props: { id: 'relations-add' } });
		expect(trigger().id).toBe('relations-add');
	});

	it('keeps the id its popover gave the trigger otherwise', () => {
		render(ReferencePicker);
		expect(trigger().id).not.toBe('');
	});
});
