<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { HTMLAttributes } from 'svelte/elements';
	import { cn } from '#lib/utils.ts';

	// Text as a machine reads or writes it: a prompt, a file, a template, a secret (web/DESIGN.md,
	// "Code blocks"). With `label` it is a region of that name, which the keyboard reaches: for a
	// block that scrolls, its height in `class`.
	let {
		label,
		secret = false,
		class: className,
		children,
		...rest
	}: Omit<HTMLAttributes<HTMLPreElement>, 'role' | 'tabindex' | 'aria-label'> & {
		label?: string;
		/** A value to take over by hand: a click selects all of it, and it breaks anywhere. */
		secret?: boolean;
		children: Snippet;
	} = $props();

	const region = $derived(label ? { role: 'region', tabindex: 0, 'aria-label': label } : {});
</script>

<pre
	class={cn(
		'overflow-auto rounded-xl border bg-surface px-3.5 py-3 font-mono text-meta leading-relaxed wrap-break-word whitespace-pre-wrap',
		secret && 'break-all select-all',
		className
	)}
	{...region}
	{...rest}>{@render children()}</pre>
