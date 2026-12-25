// Why it is built so: `.knowledge/architecture/lekto-reasons-web-tests-routes.md`.
import { render, screen, waitFor, within } from '@testing-library/svelte';
import { tick } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { m } from '#lib/paraglide/messages.js';
import { session } from '#lib/session.svelte.ts';
import { goTo } from '#lib/testing/page-state.svelte.ts';
import { signIn } from '#lib/testing/session.ts';
import type { Right } from '#lib/token-rights.ts';
import Page from './+page.svelte';

// The tabs stand in by a stub of their name; each says when its code is loaded.
const { loaded, stub } = vi.hoisted(() => {
	const loaded = new Set<string>();
	const stub = async (name: string) => {
		loaded.add(name);
		const { default: Stub } = await import('#lib/testing/Stub.svelte');
		return { default: ((at, props) => Stub(at, { ...props, name })) as typeof Stub };
	};
	return { loaded, stub };
});
vi.mock('$app/state', () => import('#lib/testing/app-state.ts'));
vi.mock('#lib/components/system/AutomationTab.svelte', () => stub('automation'));
vi.mock('#lib/components/system/ClassifierTab.svelte', () => stub('classifier'));
vi.mock('#lib/components/system/JobsTab.svelte', () => stub('jobs'));
vi.mock('#lib/components/system/SearchTab.svelte', () => stub('search'));
vi.mock('#lib/components/system/IntakeTab.svelte', () => stub('intake'));
// The update notice, which asks the API for the version, stands in by a stub.
vi.mock('#lib/components/system/UpdateNotice.svelte', () => import('#lib/testing/Stub.svelte'));

afterEach(() => session.clear());

describe('the page "System"', () => {
	// The channels are the intake's, the configuration the system's.
	it.each([
		['who holds no role', [], []],
		['who manages the intake', ['manage:intake'], [m.system_tab_intake]],
		['who manages the system', ['manage:system'], [m.system_tab_configuration]]
	] as [string, Right[], (() => string)[]][])('names %s only their tabs', (_, roles, more) => {
		signIn('user', { roles });
		goTo('/ui/system');
		render(Page);
		const bar = screen.getByRole('navigation', { name: m.system_tabs() });
		expect(
			within(bar)
				.getAllByRole('link')
				.map((link) => link.textContent.trim())
		).toEqual(
			[
				m.system_tab_jobs,
				m.system_tab_automation,
				m.system_tab_classifier,
				m.system_tab_search,
				...more
			].map((label) => label())
		);
	});

	it('opens a tab by its address only for who has its right', async () => {
		signIn('user');
		goTo('/ui/system?tab=intake');
		const { container } = render(Page);
		const shown = (tab: string) => container.querySelector(`[data-stub="${tab}"]`) !== null;
		expect([shown('jobs'), shown('intake')]).toEqual([true, false]);
		signIn('user', { roles: ['manage:intake'] });
		await tick();
		expect([shown('jobs'), shown('intake')]).toEqual([false, true]);
	});

	it('opens on the jobs, and loads the code of the tabs with charts when they are shown', async () => {
		signIn('admin');
		goTo('/ui/system');
		const { container } = render(Page);
		expect(container.querySelector('[data-stub="jobs"]')).not.toBeNull();
		expect(loaded).not.toContain('automation');
		expect(loaded).not.toContain('classifier');

		goTo('/ui/system?tab=automation');
		await waitFor(() => expect(loaded).toContain('automation'));
		expect(loaded).not.toContain('classifier');
		goTo('/ui/system?tab=classifier');
		await waitFor(() => expect(loaded).toContain('classifier'));
	});
});
