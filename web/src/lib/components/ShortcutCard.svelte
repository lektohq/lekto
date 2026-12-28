<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import { onMount } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import { cn } from '#lib/utils.ts';
	import Check from '@lucide/svelte/icons/check';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import SecretDialog from '#lib/components/SecretDialog.svelte';
	import SecretField from '#lib/components/SecretField.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { quoted } from '#lib/i18n.ts';
	import type { AppleDevice } from '#lib/install.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { lektoAddress, SHORTCUT_NAME } from '#lib/apple-shortcut.ts';
	import { stillHere } from '#lib/still-here.ts';
	import { tokens, tokensChanged } from '#lib/tokens.svelte.ts';

	// The shortcut "An Lekto senden" (web/DESIGN.md, "App"), on iPhone, iPad and Mac only: setting
	// it up creates a token that may only upload and shows it with Lekto's address, in the order
	// the Shortcuts app asks for them, and the link that adds the shortcut there.
	// `link`: the server's (`LEKTO_UI_SHORTCUT_URL`); the card stands only where there is one.
	let { device, link }: { device: AppleDevice; link: string } = $props();

	let busy = $state(false);
	let token = $state<string | null>(null);
	const address = lektoAddress(window.location.origin);
	// Not known (not read, or the read failed) reads as not set up: the card offers it.
	const ready = $derived(tokens.hasUploadToken ?? false);
	const ways = [
		{
			title: m.apple_shortcut_way_phone(),
			path: m.apple_shortcut_share_path({ name: SHORTCUT_NAME })
		},
		{
			title: m.apple_shortcut_way_mac(),
			path: m.apple_shortcut_share_path({ name: SHORTCUT_NAME })
		},
		{
			title: m.apple_shortcut_way_finder(),
			path: m.apple_shortcut_finder_path({ name: SHORTCUT_NAME })
		}
	];

	// Anew as the card opens, and whenever a token is created or revoked here or in the list below.
	onMount(() => void tokens.load(true));
	$effect(() => void tokens.load());

	const here = stillHere();
	async function setUp() {
		if (busy) return;
		busy = true;
		const still = here();
		try {
			const created = await unwrap(
				api.POST('/api/v1/auth/tokens', {
					body: { name: m.apple_shortcut_token_name({ device }), scope: 'upload', expires_at: null }
				})
			);
			if (still()) token = created.token;
			else
				toast.warning(m.token_created(), {
					description: m.token_unseen({ name: quoted(created.name) })
				});
			tokensChanged();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}
</script>

<!-- The action under the text, not beside the title. -->
<Card.Root>
	<Card.Header>
		<Card.Title class="flex flex-wrap items-center gap-2">
			{m.apple_shortcut_title()}
			{#if ready}
				<Badge variant="green"><Check aria-hidden="true" />{m.apple_shortcut_ready()}</Badge>
			{/if}
		</Card.Title>
		<Card.Description>{m.apple_shortcut_text()}</Card.Description>
	</Card.Header>
	<Card.Content class="flex flex-col gap-4">
		{#if ready}
			<ul class="grid gap-2 text-sm sm:grid-cols-3">
				{#each ways as way (way.title)}
					<li class={cn(cardVariants({ size: 'sm' }), 'text-muted-foreground')}>
						<span class="block font-medium text-foreground">{way.title}</span>
						{way.path}
					</li>
				{/each}
			</ul>
		{/if}
		<Button variant={ready ? 'outline' : 'default'} class="self-start" {busy} onclick={setUp}>
			{ready ? m.apple_shortcut_another() : m.apple_shortcut_set_up()}
		</Button>
	</Card.Content>
</Card.Root>

<SecretDialog
	secret={token}
	title={m.apple_shortcut_dialog_title()}
	description={m.apple_shortcut_dialog_text({ name: SHORTCUT_NAME })}
	field={{ label: m.apple_shortcut_token_label(), hint: m.token_created_hint() }}
	onclose={() => (token = null)}
>
	{#snippet extra()}
		<SecretField label={m.apple_shortcut_address_label()} value={address} />
	{/snippet}
	{#snippet action()}
		<Button href={link} target="_blank" rel="noopener noreferrer">{m.apple_shortcut_add()}</Button>
	{/snippet}
</SecretDialog>
