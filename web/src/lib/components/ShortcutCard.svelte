<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import { cn } from '#lib/utils.ts';
	import Check from '@lucide/svelte/icons/check';
	import Copy from '@lucide/svelte/icons/copy';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { writeClipboard } from '#lib/clipboard.ts';
	import { reportError } from '#lib/errors.ts';
	import type { AppleDevice } from '#lib/install.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { lektoAddress, SHORTCUT_NAME } from '#lib/apple-shortcut.ts';
	import { tokens, tokensChanged } from '#lib/tokens.svelte.ts';

	// The shortcut "An Lekto senden" (web/DESIGN.md, "App"), on iPhone, iPad and Mac only: setting
	// it up creates a token that may only upload and shows it with Lekto's address, in the order
	// the Shortcuts app asks for them, and the link that adds the shortcut there.
	// `link`: the server's (`LEKTO_UI_SHORTCUT_URL`); the card stands only where there is one.
	let { device, link }: { device: AppleDevice; link: string } = $props();

	let busy = $state(false);
	let token = $state<string | null>(null);
	let copied = $state<'token' | 'address' | null>(null);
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

	$effect(() => void tokens.load());

	async function setUp() {
		if (busy) return;
		busy = true;
		try {
			const created = await unwrap(
				api.POST('/api/v1/auth/tokens', {
					body: { name: m.apple_shortcut_token_name({ device }), scope: 'upload', expires_at: null }
				})
			);
			token = created.token;
			copied = null;
			tokensChanged();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	async function copy(what: 'token' | 'address') {
		const text = what === 'token' ? token : address;
		if (text && (await writeClipboard(text))) copied = what;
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

<Dialog.Root bind:open={() => token !== null, (open) => !open && (token = null)}>
	<!-- The token is shown once: a click beside the dialog does not close it. -->
	<Dialog.Content size="md" interactOutsideBehavior="ignore">
		<Dialog.Header>
			<Dialog.Title>{m.apple_shortcut_dialog_title()}</Dialog.Title>
			<Dialog.Description>
				{m.apple_shortcut_dialog_text({ name: SHORTCUT_NAME })}
			</Dialog.Description>
		</Dialog.Header>
		{#if token}
			{@render field('token', m.apple_shortcut_token_label(), token, m.token_created_hint())}
			{@render field('address', m.apple_shortcut_address_label(), address)}
			<Dialog.Footer>
				<Button variant="outline" onclick={() => (token = null)}>{m.secret_done()}</Button>
				<Button href={link} target="_blank" rel="noopener noreferrer">
					{m.apple_shortcut_add()}
				</Button>
			</Dialog.Footer>
		{/if}
	</Dialog.Content>
</Dialog.Root>

{#snippet field(what: 'token' | 'address', label: string, value: string, hint?: string)}
	<div class="flex flex-col gap-1.5">
		<p class="text-sm font-medium">{label}</p>
		<div class="flex items-center gap-1 rounded-xl border bg-secondary py-1 pr-1 pl-3">
			<span class="min-w-0 flex-1 font-mono text-sm break-all select-all">{value}</span>
			<IconButton label={m.apple_shortcut_copy({ what: label })} onclick={() => void copy(what)}>
				{#if copied === what}<Check aria-hidden="true" />{:else}<Copy aria-hidden="true" />{/if}
			</IconButton>
		</div>
		{#if hint}<p class="text-sm text-muted-foreground">{hint}</p>{/if}
	</div>
{/snippet}
