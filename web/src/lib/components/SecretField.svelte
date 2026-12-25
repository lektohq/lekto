<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import Copy from '@lucide/svelte/icons/copy';
	import IconButton from '#lib/components/IconButton.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { writeClipboard } from '#lib/clipboard.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { onChange } from '#lib/watch.svelte.ts';

	// A value to take over by hand, under its name, with a button that copies it (`copied`); where
	// that failed, it says so below, and the text stays selectable.
	let {
		label,
		value,
		hint,
		copied = $bindable(false)
	}: { label: string; value: string; hint?: string; copied?: boolean } = $props();

	let failed = $state(false);
	onChange(
		() => value,
		() => (copied = failed = false)
	);

	async function copy() {
		copied = await writeClipboard(value);
		failed = !copied;
	}
</script>

<div class="flex flex-col gap-1.5">
	<p class="text-sm font-medium">{label}</p>
	<div class="flex items-center gap-1 rounded-xl border bg-secondary py-1 pr-1 pl-3">
		<span class="min-w-0 flex-1 font-mono text-sm break-all select-all">{value}</span>
		<IconButton label={m.apple_shortcut_copy({ what: label })} onclick={copy}>
			{#if copied}<Check aria-hidden="true" />{:else}<Copy aria-hidden="true" />{/if}
		</IconButton>
	</div>
	{#if failed}<Field.Error>{m.copy_failed()}</Field.Error>{/if}
	{#if hint}<p class="text-sm text-muted-foreground">{hint}</p>{/if}
</div>
