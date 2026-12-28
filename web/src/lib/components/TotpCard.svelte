<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import { renderSVG } from 'uqr';
	import { toast } from 'svelte-sonner';
	import { focusHeading } from '#lib/after-delete.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import CodeBlock from '#lib/components/CodeBlock.svelte';
	import CodeDialog from '#lib/components/CodeDialog.svelte';
	import PasswordDialog from '#lib/components/PasswordDialog.svelte';
	import SecretDialog from '#lib/components/SecretDialog.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { stillHere } from '#lib/still-here.ts';

	type Setup = components['schemas']['TotpSetupOut'];

	// Second factor: set up with the password and a QR code (the secret as text next to it),
	// confirm with a code, recovery codes shown once, new codes, turn off. The API checks every
	// code. The password first: a session alone sets up no factor of its own; an account
	// without one signs in through its provider, which asks for no code of Lekto's.
	let {
		enabled,
		hasPassword,
		onchanged
	}: { enabled: boolean; hasPassword: boolean; onchanged: () => void } = $props();

	let setup = $state<Setup | null>(null);
	let confirming = $state(false);
	let disabling = $state(false);
	let renewing = $state(false);
	let codes = $state<string | null>(null);
	let asking = $state(false);
	let title = $state<HTMLElement | null>(null);

	const qr = $derived(setup ? renderSVG(setup.otpauth_uri, { border: 2 }) : '');

	async function start(password: string) {
		setup = await unwrap(api.POST('/api/v1/auth/totp', { body: { password } }));
		// The code stands in the place of the button: read on from the card's title.
		focusHeading(title);
	}

	const here = stillHere();
	/** Show the recovery codes that `answer` brings; who left meanwhile reads that nobody saw them. */
	async function showCodes(answer: Promise<{ recovery_codes: string[] }>, done: () => string) {
		const still = here();
		const { recovery_codes } = await answer;
		if (still()) codes = recovery_codes.join('\n');
		else toast.warning(done(), { description: m.totp_codes_unseen() });
	}

	async function confirm(code: string) {
		await showCodes(
			unwrap(api.POST('/api/v1/auth/totp/confirm', { body: { code } })),
			m.totp_enabled
		);
		setup = null;
		onchanged();
	}

	async function disable(code: string) {
		await unwrap(api.POST('/api/v1/auth/totp/disable', { body: { code } }));
		toast.success(m.totp_disabled());
		onchanged();
	}

	async function renew(code: string) {
		await showCodes(
			unwrap(api.POST('/api/v1/auth/totp/recovery-codes', { body: { code } })),
			m.totp_codes_renewed
		);
	}
</script>

<Card.Root>
	<Card.Header>
		<Card.Title bind:ref={title} class="flex items-center gap-2">
			{m.totp_title()}
			<Badge variant={enabled ? 'green' : 'muted'}>
				{#if enabled}<Check aria-hidden="true" />{/if}
				{enabled ? m.totp_on() : m.totp_off()}
			</Badge>
		</Card.Title>
		<Card.Description>{m.totp_hint()}</Card.Description>
	</Card.Header>
	<Card.Content class="flex flex-col gap-4">
		{#if setup}
			<div class="flex flex-wrap items-start gap-6">
				<div
					class="size-44 shrink-0 rounded-xl border bg-white p-1 [&>svg]:size-full"
					role="img"
					aria-label={m.totp_qr_label()}
				>
					<!-- eslint-disable-next-line svelte/no-at-html-tags -- SVG drawn by uqr from the setup URI -->
					{@html qr}
				</div>
				<div class="flex min-w-0 flex-1 flex-col gap-2">
					<p class="text-sm">{m.totp_scan()}</p>
					<p class="text-sm text-muted-foreground">{m.totp_manual()}</p>
					<CodeBlock secret>{setup.secret}</CodeBlock>
				</div>
			</div>
			<div class="flex justify-end gap-2">
				<Button variant="ghost" onclick={() => (setup = null)}>{m.cancel()}</Button>
				<Button onclick={() => (confirming = true)}>{m.totp_confirm()}</Button>
			</div>
		{:else if enabled}
			<div class="flex flex-wrap gap-2">
				<Button variant="outline" onclick={() => (renewing = true)}>{m.totp_renew_codes()}</Button>
				<Button variant="outline" onclick={() => (disabling = true)}>{m.totp_disable()}</Button>
			</div>
		{:else if hasPassword}
			<div>
				<Button onclick={() => (asking = true)}>{m.totp_setup()}</Button>
			</div>
		{:else}
			<p class="text-sm text-muted-foreground">{m.totp_needs_password_hint()}</p>
		{/if}
	</Card.Content>
</Card.Root>

<PasswordDialog
	bind:open={asking}
	title={m.totp_title()}
	description={m.totp_password_hint()}
	submitLabel={m.totp_setup()}
	onsubmit={start}
/>
<CodeDialog
	bind:open={confirming}
	title={m.totp_confirm()}
	description={m.totp_confirm_hint()}
	submitLabel={m.totp_turn_on()}
	onsubmit={confirm}
/>
<CodeDialog
	bind:open={disabling}
	title={m.totp_disable()}
	description={m.totp_disable_hint()}
	submitLabel={m.totp_disable()}
	destructive
	onsubmit={disable}
/>
<CodeDialog
	bind:open={renewing}
	title={m.totp_new_codes()}
	description={m.totp_new_codes_hint()}
	submitLabel={m.totp_renew_codes()}
	shortSubmitLabel={m.totp_renew_codes_short()}
	onsubmit={renew}
/>
<SecretDialog
	secret={codes}
	title={m.totp_codes_title()}
	description={m.totp_codes_hint()}
	onclose={() => (codes = null)}
/>
