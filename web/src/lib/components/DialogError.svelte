<script lang="ts">
	import * as Field from '#lib/components/ui/field/index.ts';
	import { phoneFrame } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';

	// Why the action of a dialog with a form failed (web/DESIGN.md, "Footers"): beside the button
	// that ran it, outside what scrolls. On a phone a band under the bar on top, wider above the
	// footer. The dialog places it (`FormDialog`, `EditorShell`).
	let {
		error,
		id,
		class: className
	}: { error: string | null; id?: string; class?: string } = $props();
</script>

{#if error}
	<Field.Error
		{id}
		class={cn('shrink-0', phoneFrame.current && 'border-b bg-destructive/5 px-4 py-2', className)}
	>
		{error}
	</Field.Error>
{/if}
