<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-dialogs.md`.
	import FormDialog from '#lib/components/FormDialog.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { forgetOnClose } from '#lib/forget.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	// A dialog that asks for the current password before a step that needs it (a second factor
	// set up, an account linked for single sign-on). The API decides whether it is right; its
	// answer shows under the field. The password goes once the dialog closes, after the step as
	// after "Abbrechen".
	let {
		open = $bindable(false),
		title,
		description,
		submitLabel,
		shortSubmitLabel,
		onsubmit
	}: {
		open?: boolean;
		title: string;
		description: string;
		submitLabel: string;
		/** The submit in the phone's bar (`FormDialog`). */
		shortSubmitLabel?: string;
		onsubmit: (password: string) => Promise<void>;
	} = $props();

	const id = $props.id();
	let password = $state('');
	forgetOnClose(
		() => open,
		() => (password = '')
	);
</script>

<FormDialog
	bind:open
	guarded={false}
	{title}
	{description}
	{submitLabel}
	{shortSubmitLabel}
	disabled={password === ''}
	action={() => onsubmit(password)}
>
	{#snippet children(error, errorId)}
		<Field.Field>
			<Field.Label for={id}>{m.password_current()}</Field.Label>
			<Input
				{id}
				type="password"
				autocomplete="current-password"
				bind:value={password}
				required
				aria-invalid={error ? true : undefined}
				aria-describedby={error ? errorId : undefined}
			/>
		</Field.Field>
	{/snippet}
</FormDialog>
