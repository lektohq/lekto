import { render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { goto } from '$app/navigation';
import { NEW_WEBHOOK } from '#lib/addresses.ts';
import { m } from '#lib/paraglide/messages.js';
import type { PresetEntry, PresetImport } from '#lib/presets.ts';
import { fakeApi, masterData } from '#lib/testing/api.ts';
import { takeFromMenu } from '#lib/testing/layers.ts';
import { presetPreviewOf, presetThingOf } from '#lib/testing/presets.ts';
import { signIn } from '#lib/testing/session.ts';
import PresetNewMenu from './PresetNewMenu.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/navigation.ts'));

const entry = (name: string, kind: PresetEntry['kind']): PresetEntry => ({
	path: `de/${name}.yaml`,
	name,
	language: 'de',
	kind,
	description: null,
	things: [{ kind, name }],
	placeholders: [],
	exists: false
});

const IMPORTED: PresetImport = {
	things: [{ kind: 'webhook', name: 'Buchhaltung', id: 'hook', action: 'created' }],
	refused: [],
	secrets: []
};

describe('the menu that makes a new thing', () => {
	const onimported = vi.fn();
	/** Takes the entry `name` of the menu for webhooks. */
	async function take(name: string) {
		render(PresetNewMenu, {
			label: m.webhook_new(),
			href: NEW_WEBHOOK,
			kind: 'webhook',
			title: m.preset_import_webhooks(),
			onimported
		});
		await takeFromMenu(screen.getByRole('button', { name: m.webhook_new() }), name);
	}

	beforeEach(() => {
		signIn('admin');
		vi.stubGlobal(
			'fetch',
			fakeApi({
				...masterData(),
				'GET /api/v1/lenses': () => [],
				'GET /api/v1/presets': () => [entry('Buchhaltung', 'webhook'), entry('Abschlag', 'rule')],
				'POST /api/v1/presets/preview': () =>
					presetPreviewOf([presetThingOf({ kind: 'webhook', name: 'Buchhaltung' })]),
				'POST /api/v1/presets/import': () => IMPORTED
			})
		);
	});

	it('goes to the page of an empty one', async () => {
		await take(m.preset_new_empty());
		expect(goto).toHaveBeenCalledExactlyOnceWith(NEW_WEBHOOK);
	});

	it('imports one of its kind from the catalog, and says what was imported', async () => {
		await take(m.preset_new_catalog());
		await userEvent.click(await screen.findByRole('checkbox', { name: /Buchhaltung/ }));
		expect(screen.queryByRole('checkbox', { name: /Abschlag/ })).toBeNull();
		await userEvent.click(screen.getByRole('button', { name: m.preset_to_preview() }));
		const apply = await screen.findByRole('button', { name: m.preset_apply() });
		await waitFor(() => expect(apply).toHaveProperty('disabled', false));
		await userEvent.click(apply);
		await waitFor(() => expect(onimported).toHaveBeenCalledExactlyOnceWith(IMPORTED));
	});

	it('opens the import where one is pasted', async () => {
		await take(m.preset_new_paste());
		expect(await screen.findByRole('textbox', { name: m.preset_yaml() })).toBeTruthy();
	});
});
