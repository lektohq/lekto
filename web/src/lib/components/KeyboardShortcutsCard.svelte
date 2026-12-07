<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
	import { onMount } from 'svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { shortcutsDialog } from '#lib/shortcuts-dialog.svelte.ts';

	// Settings › Profil (web/DESIGN.md, "Keyboard shortcuts"): whether the shortcuts of a single
	// key act, for this user on every device, and the way to all of them. The dialog's link
	// leads here (`#shortcuts`); the card stands only once the profile is read, so it brings
	// itself into view.
	let card = $state<HTMLElement | null>(null);

	onMount(() => {
		if (location.hash === '#shortcuts') card?.scrollIntoView({ block: 'start' });
	});
</script>

<Card.Root bind:ref={card} id="shortcuts" class="scroll-mt-24">
	<Card.Header><Card.Title>{m.settings_shortcuts_title()}</Card.Title></Card.Header>
	<Card.Content class="flex flex-col gap-3">
		<SwitchRow
			bind:checked={
				() => session.characterKeys, (on) => void session.setCharacterKeys(on).catch(reportError)
			}
			label={m.settings_character_keys()}
			line={m.settings_character_keys_line()}
			hint={m.settings_character_keys_hint()}
		/>
		<div>
			<Button variant="outline" onclick={() => (shortcutsDialog.open = true)}>
				{m.settings_shortcuts_show()}
			</Button>
		</div>
	</Card.Content>
</Card.Root>
