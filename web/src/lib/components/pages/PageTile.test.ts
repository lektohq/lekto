import { render, screen } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { TURNED } from '#lib/page-edit.ts';
import PageTile from './PageTile.svelte';

const props = { image: '/pages/3', label: 'Seite 3', onchoose: vi.fn<(range: boolean) => void>() };

describe('PageTile', () => {
	it('chooses the page by a click anywhere on it, with Shift up to here', async () => {
		const user = userEvent.setup();
		const { container } = render(PageTile, props);
		await user.click(container.querySelector('img')!);
		expect(props.onchoose).toHaveBeenLastCalledWith(false);
		await user.keyboard('{Shift>}');
		await user.click(screen.getByText('Seite 3'));
		await user.keyboard('{/Shift}');
		expect(props.onchoose).toHaveBeenLastCalledWith(true);
		expect(props.onchoose).toHaveBeenCalledTimes(2);
	});

	it.each([0, 90, 180, 270] as const)('shows the page turned by %s as it will be', (rotate) => {
		const { container } = render(PageTile, { ...props, rotate });
		const turned = Object.values(TURNED).filter((name) => name !== '');
		const classes = [...container.querySelector('img')!.classList];
		expect(classes.filter((name) => turned.includes(name)).join('')).toBe(TURNED[rotate]);
	});
});
