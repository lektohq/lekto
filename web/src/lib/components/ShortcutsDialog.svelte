<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-keyboard.md`.
	import { page } from '$app/state';
	import { PAGES, settingsHref } from '#lib/addresses.ts';
	import KeyHint from '#lib/components/KeyHint.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { LAYER_BODY } from '#lib/components/ui/layer-look.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reaches } from '#lib/sections.ts';
	import { session } from '#lib/session.svelte.ts';
	import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';
	import {
		AREAS,
		keyCaps,
		shortcutsOf,
		switchable,
		type Shortcut,
		type ShortcutArea,
		type ShortcutPage
	} from '#lib/shortcuts.ts';
	import { cn } from '#lib/utils.ts';

	// Every shortcut of the web UI by area (web/DESIGN.md, "Keyboard shortcuts"), the page's own
	// areas first and marked, with only what acts on the page; an admin's only for who reaches it.
	// Below, whether the shortcuts of a single key are on, and the way to the switch. With them
	// off those stand muted: they do nothing.

	const TITLES: Record<ShortcutArea, () => string> = {
		everywhere: m.shortcuts_area_everywhere,
		lists: m.shortcuts_area_lists,
		document: m.shortcuts_area_document,
		viewer: m.shortcuts_area_viewer,
		dialogs: m.shortcuts_area_dialogs
	};
	const NOTES: Partial<Record<ShortcutArea, () => string>> = {
		lists: m.shortcuts_area_lists_note,
		viewer: m.shortcuts_area_viewer_note
	};

	/** The areas of the page that is shown, by its path, and the list it is. */
	function pageAreas(path: string): { areas: ShortcutArea[]; list: ShortcutPage | null } {
		if (path === PAGES.documents) return { areas: ['lists'], list: 'documents' };
		if (path === PAGES.inbox) return { areas: ['lists'], list: 'inbox' };
		if (path.startsWith(`${PAGES.documents}/`))
			return { areas: ['document', 'viewer'], list: null };
		return { areas: [], list: null };
	}

	let list = $state<HTMLElement | null>(null);

	const shown = $derived(pageAreas(page.url.pathname));
	const own = $derived(shown.areas);
	const areas = $derived([...own, ...AREAS.filter((area) => !own.includes(area))]);

	/** What the dialog lists of `area`: of the page's own, only what acts on the page. */
	function listed(area: ShortcutArea): Shortcut[] {
		return shortcutsOf(area, reaches, own.includes(area) ? shown.list : null);
	}

	/** The ways to press a shortcut as rows of keys: a long run of alternatives (the tabs 1 to 6)
	 * shows its first and last. */
	function ways(shortcut: Shortcut): (readonly string[])[] {
		const all = shortcut.keys;
		return all.length > 3 ? [all[0], ['…'], all[all.length - 1]] : [...all];
	}
</script>

<Dialog.Root bind:open={shortcutsDialog.open}>
	<!-- Nothing in it to fill in: its list takes the focus as it opens, not the link in the
	     footer, so that the keys scroll it at once. -->
	<Dialog.Content
		size="xl"
		onOpenAutoFocus={(event) => {
			event.preventDefault();
			// From its title on, also where the dialog scrolls as a whole.
			list?.focus({ preventScroll: true });
		}}
		class="flex flex-col"
	>
		<Dialog.Header>
			<Dialog.Title>{m.shortcuts_title()}</Dialog.Title>
			<Dialog.Description>{m.shortcuts_description()}</Dialog.Description>
		</Dialog.Header>
		<!-- It scrolls: a region the keyboard reaches. -->
		<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
		<div
			bind:this={list}
			role="region"
			tabindex="0"
			aria-label={m.shortcuts_title()}
			class={cn(LAYER_BODY, '-mx-5 border-y px-5 py-4')}
		>
			<div class="gap-x-10 sm:columns-2">
				{#each areas as area (area)}
					<section class="mb-6 break-inside-avoid last:mb-0" aria-labelledby="shortcuts-{area}">
						<div class="flex flex-wrap items-center gap-2 pb-1.5">
							<h3 id="shortcuts-{area}" class="text-sm font-semibold">{TITLES[area]()}</h3>
							{#if own.includes(area)}
								<span
									class="rounded-full bg-primary/10 px-2 text-micro leading-5 font-medium text-primary"
								>
									{m.shortcuts_this_page()}
								</span>
							{/if}
							{#if NOTES[area]}
								<span class="text-meta text-muted-foreground">{NOTES[area]()}</span>
							{/if}
						</div>
						<dl>
							{#each listed(area) as shortcut (shortcut)}
								<div
									class={cn(
										'flex min-h-8 items-center justify-between gap-3 border-t py-1',
										!session.characterKeys && switchable(shortcut) && 'opacity-50'
									)}
								>
									<dt>{shortcut.label()}</dt>
									<dd class="flex shrink-0 items-center gap-1 whitespace-nowrap">
										{#each ways(shortcut) as way, index (index)}
											{#each way as key, step (step)}
												{#if step > 0}
													<span class="text-meta text-muted-foreground">{m.shortcuts_then()}</span>
												{/if}
												{#if key === '…'}
													<span class="text-muted-foreground">…</span>
												{:else}
													{#each keyCaps(key) as cap, place (place)}<KeyHint
															key={cap}
															spoken
														/>{/each}
												{/if}
											{/each}
										{/each}
									</dd>
								</div>
							{/each}
						</dl>
					</section>
				{/each}
			</div>
		</div>
		<Dialog.Footer class="items-center">
			<p class="min-w-0 flex-1 text-meta text-muted-foreground">
				{session.characterKeys ? m.shortcuts_character_keys_on() : m.shortcuts_character_keys_off()}
				<a
					href="{settingsHref('profile')}#shortcuts"
					class="text-brand underline underline-offset-2"
					onclick={() => (shortcutsDialog.open = false)}
				>
					{m.shortcuts_change()}
				</a>
			</p>
			<Button onclick={() => (shortcutsDialog.open = false)}>{m.shortcuts_done()}</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
