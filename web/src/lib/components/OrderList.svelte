<script lang="ts" generics="T">
	import ArrowDown from '@lucide/svelte/icons/arrow-down';
	import ArrowUp from '@lucide/svelte/icons/arrow-up';
	import GripVertical from '@lucide/svelte/icons/grip-vertical';
	import { tick, type Snippet } from 'svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { cn } from '#lib/utils.ts';

	// A list a person puts in order (web/DESIGN.md, "Lists"): one card, a row per item with a
	// grip, its name and the arrows up and down; a mouse moves a row by dragging it. `aside`
	// stands between the name and the arrows, `end` after them. The card keeps its height where
	// it stands in a scrolling column, and on a phone the arrows' hit areas do not overlap.
	let {
		items = $bindable(),
		key,
		name,
		labelledby,
		aside,
		end,
		class: className
	}: {
		items: T[];
		key: (item: T) => string;
		name: (item: T) => string;
		/** The id of the text that names the list. */
		labelledby: string;
		aside?: Snippet<[T]>;
		end?: Snippet<[T]>;
		class?: string;
	} = $props();

	let dragged = $state<number | null>(null);

	function move(from: number, to: number) {
		if (to < 0 || to >= items.length || from === to) return;
		const next = [...items];
		const [item] = next.splice(from, 1);
		next.splice(to, 0, item);
		items = next;
	}

	// An arrow moves the row by one. Where that is the end, the arrow is disabled and would drop
	// the focus: it goes to the other arrow of the row, which moves the row back.
	async function step(event: MouseEvent, index: number, by: 1 | -1) {
		const row = (event.currentTarget as HTMLElement).closest('li');
		const to = index + by;
		move(index, to);
		if (to !== 0 && to !== items.length - 1) return;
		await tick();
		row?.querySelector<HTMLElement>(`[data-order="${by === -1 ? 'down' : 'up'}"]`)?.focus();
	}
</script>

<Card.Root
	as="ol"
	size="flush"
	tone="inset"
	class={cn('flex shrink-0 flex-col divide-y overflow-hidden', className)}
	aria-labelledby={labelledby}
>
	{#each items as item, index (key(item))}
		{const label = $derived(name(item))}
		<li
			draggable="true"
			ondragstart={() => (dragged = index)}
			ondragover={(event) => event.preventDefault()}
			ondrop={(event) => {
				event.preventDefault();
				if (dragged !== null) move(dragged, index);
				dragged = null;
			}}
			ondragend={() => (dragged = null)}
			class="flex h-10 items-center gap-2 pr-1 pl-2 text-sm max-sm:h-11 max-sm:gap-3"
		>
			<GripVertical class="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
			<span class="min-w-0 flex-1 truncate">{label}</span>
			{@render aside?.(item)}
			<IconButton
				size="sm"
				label={m.order_up({ name: label })}
				disabled={index === 0}
				data-order="up"
				onclick={(event) => step(event, index, -1)}
			>
				<ArrowUp aria-hidden="true" />
			</IconButton>
			<IconButton
				size="sm"
				label={m.order_down({ name: label })}
				disabled={index === items.length - 1}
				data-order="down"
				onclick={(event) => step(event, index, 1)}
			>
				<ArrowDown aria-hidden="true" />
			</IconButton>
			{@render end?.(item)}
		</li>
	{/each}
</Card.Root>
