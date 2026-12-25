import { fireEvent, render } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import ContactAvatar from './ContactAvatar.svelte';

describe('ContactAvatar', () => {
	it('shows the initials of a contact without a logo', () => {
		const { container } = render(ContactAvatar, {
			contact: { name: 'Stadtwerke Muster', logo: null }
		});
		expect(container.querySelector('[data-initials]')?.textContent?.trim()).toBe('SM');
		expect(container.querySelector('img')).toBeNull();
	});

	it('shows the logo, and the initials when it cannot be loaded', async () => {
		const url = '/api/v1/contacts/c1/logo?v=1';
		const { container } = render(ContactAvatar, {
			contact: { name: 'Nord Muster Versicherungsgruppe', logo: { url } },
			size: 'lg'
		});
		const image = container.querySelector('img');
		expect(image?.getAttribute('src')).toBe(url);
		expect(image?.getAttribute('alt')).toBe('');
		await fireEvent.error(image!);
		expect(container.querySelector('img')).toBeNull();
		expect(container.querySelector('[data-initials]')?.textContent?.trim()).toBe('NV');
	});

	it('shows a new logo where the one before could not be loaded', async () => {
		const logo = (v: number) => ({
			contact: { name: 'Muster', logo: { url: `/api/v1/contacts/c1/logo?v=${v}` } }
		});
		const { container, rerender } = render(ContactAvatar, logo(1));
		await fireEvent.error(container.querySelector('img')!);
		await rerender(logo(2));
		expect(container.querySelector('img')?.getAttribute('src')).toBe(logo(2).contact.logo.url);
	});
});
