<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { formErrors } from '#lib/errors.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { tokens } from '#lib/tokens.svelte.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';

	// Changing the password ends every session and starts a new one for this browser.
	let current = $state('');
	let next = $state('');
	let revoke = $state(false);
	// The fields that show their own error.
	const SHOWN = new Set(['current_password', 'new_password']);
	let errors = $state<Record<string, string>>({});
	let problem = $state<string | null>(null);
	let busy = $state(false);

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		busy = true;
		errors = {};
		problem = null;
		try {
			const started = await unwrap(
				api.POST('/api/v1/auth/password', {
					body: { current_password: current, new_password: next, revoke_tokens: revoke }
				})
			);
			session.start(started);
			if (revoke) tokens.revoked();
			current = next = '';
			revoke = false;
			toast.success(m.password_changed());
		} catch (error) {
			({ fields: errors, line: problem } = formErrors(error, (field) => SHOWN.has(field)));
		} finally {
			busy = false;
		}
	}
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>{m.password_title()}</Card.Title>
		<Card.Description>{m.password_hint()}</Card.Description>
	</Card.Header>
	<Card.Content>
		<form class="flex max-w-md flex-col gap-4" onsubmit={submit} novalidate>
			<!-- For a password manager: whose new password it is (no field anybody sees). -->
			<input
				type="text"
				name="username"
				autocomplete="username"
				value={session.user?.username ?? ''}
				readonly
				hidden
			/>
			<Field.Field>
				<Field.Label for="pw-current">{m.password_current()}</Field.Label>
				<Input
					id="pw-current"
					type="password"
					autocomplete="current-password"
					bind:value={current}
					required
					aria-invalid={errors.current_password ? true : undefined}
					aria-describedby={errors.current_password ? 'pw-current-error' : undefined}
				/>
				{#if errors.current_password}<Field.Error id="pw-current-error">
						{errors.current_password}
					</Field.Error>{/if}
			</Field.Field>
			<Field.Field>
				<Field.Label for="pw-new">{m.password_new()}</Field.Label>
				<Input
					id="pw-new"
					type="password"
					autocomplete="new-password"
					bind:value={next}
					required
					aria-invalid={errors.new_password ? true : undefined}
					aria-describedby={errors.new_password ? 'pw-new-error' : undefined}
				/>
				<Field.Description>{m.password_rules()}</Field.Description>
				{#if errors.new_password}<Field.Error id="pw-new-error">
						{errors.new_password}
					</Field.Error>{/if}
			</Field.Field>
			<div class="flex flex-col gap-1.5">
				<Choice bind:checked={revoke} class="font-medium" aria-describedby="pw-revoke-hint">
					{m.password_revoke_tokens()}
				</Choice>
				<p id="pw-revoke-hint" class="pl-6 text-sm text-muted-foreground">
					{m.password_revoke_tokens_hint()}
				</p>
			</div>
			{#if problem}<p role="alert" class="text-sm text-destructive">{problem}</p>{/if}
			<div>
				<Button type="submit" {busy} disabled={current === '' || next === ''}>
					{m.password_change()}
				</Button>
			</div>
		</form>
	</Card.Content>
</Card.Root>
