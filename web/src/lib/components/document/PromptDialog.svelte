<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import Copy from '@lucide/svelte/icons/copy';
	import FileText from '@lucide/svelte/icons/file-text';
	import ListTodo from '@lucide/svelte/icons/list-todo';
	import MessageSquare from '@lucide/svelte/icons/message-square';
	import MessageSquareReply from '@lucide/svelte/icons/message-square-reply';
	import RotateCcw from '@lucide/svelte/icons/rotate-ccw';
	import Settings2 from '@lucide/svelte/icons/settings-2';
	import { toast } from 'svelte-sonner';
	import type { components } from '#lib/api/schema.ts';
	import { writeClipboard } from '#lib/clipboard.ts';
	import CodeBlock from '#lib/components/CodeBlock.svelte';
	import DialogError from '#lib/components/DialogError.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import * as Dialog from '#lib/components/ui/dialog/index.ts';
	import { formatList, formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { splitInput } from '#lib/usage.ts';
	import { onChange } from '#lib/watch.svelte.ts';

	type Part = 'system' | 'document' | 'task' | 'retry' | 'user' | 'answer';
	// In the order they were sent; the answer last. On a phone the icons only (up to five parts).
	const PARTS: { part: Part; label: () => string; icon: typeof Copy }[] = [
		{ part: 'system', label: m.prompt_system, icon: Settings2 },
		{ part: 'document', label: m.prompt_document, icon: FileText },
		{ part: 'task', label: m.prompt_task, icon: ListTodo },
		{ part: 'retry', label: m.prompt_retry, icon: RotateCcw },
		{ part: 'user', label: m.prompt_user, icon: MessageSquare },
		{ part: 'answer', label: m.prompt_answer, icon: MessageSquareReply }
	];
	const SENT: readonly Part[] = ['system', 'document', 'task', 'retry', 'user'];

	type Call = components['schemas']['ModelCallOut'];

	// What a node sent to the language model and what came back: the system prompt, the
	// document, the task and, once more after an unfit answer, the note to answer again (since
	// `propose-6`; before, and for a page the VLM read, one message), and the answer, each with
	// its length and tokens (the input tokens split by characters). A webhook that answered for
	// the model got no system message: the context and its answer.
	let {
		open = $bindable(false),
		title,
		meta,
		calls
	}: { open?: boolean; title: string; meta: string; calls: readonly Call[] } = $props();

	let chosenPart = $state<Part>('system');
	// The attempt chosen, among the calls it was chosen from: another prompt in the same dialog
	// starts at the first again.
	let chosen = $state.raw<{ among: readonly Call[]; index: number } | null>(null);
	const attempt = $derived(chosen?.among === calls ? chosen.index : 0);

	const call = $derived(calls[Math.min(attempt, calls.length - 1)] ?? null);
	// Each call by its request: the attempts of the first, then a further one (the facts, the fields of another type).
	function callLabel(index: number): string {
		const of = calls[index];
		const same = calls.filter((other) => other.request === of.request);
		const number = same.indexOf(of) + 1;
		if (of.request === 'facts') {
			return same.length > 1 ? m.prompt_facts_attempt({ number }) : m.prompt_facts();
		}
		if (of.request === 'type') {
			return same.length > 1 ? m.prompt_type_attempt({ number }) : m.prompt_type();
		}
		if (same.length > 1) return m.prompt_attempt({ number, total: formatNumber(same.length) });
		return m.prompt_proposal();
	}
	const callOptions = $derived(
		[...calls.keys()].map((index) => ({ value: String(index), label: callLabel(index) }))
	);
	const text = (of: Call, which: Part) => of[which] ?? '';
	// The parts the call has: those it sent, and the answer.
	const shown = $derived(
		PARTS.filter((entry) => entry.part === 'answer' || (call && text(call, entry.part) !== ''))
	);
	const part = $derived(
		shown.some((entry) => entry.part === chosenPart) ? chosenPart : shown[0].part
	);
	const body = $derived(call ? text(call, part) : '');
	// An answer Lekto read only a part of (the last JSON object of one that corrected itself):
	// the rest before and after it, struck through. In code points, as the API counts.
	const pieces = $derived.by(() => {
		const read = part === 'answer' ? call?.read : null;
		if (!read) return null;
		const chars = Array.from(body);
		return {
			before: chars.slice(0, read.start).join(''),
			read: chars.slice(read.start, read.end).join(''),
			after: chars.slice(read.end).join('')
		};
	});
	// The page images that went in the document's message after its text, named with it.
	const images = $derived(
		part === 'document' && call && call.images.length > 0
			? m.prompt_images({
					pages: formatList(
						call.images.map((image) =>
							m.prompt_image({
								page: formatNumber(image.page),
								width: formatNumber(image.width),
								height: formatNumber(image.height)
							})
						)
					)
				})
			: null
	);
	const size = $derived.by(() => {
		if (!call) return '';
		const characters = formatNumber(body.length);
		const { input_tokens: input, output_tokens: output } = call;
		if (part === 'answer') {
			return output === null
				? m.prompt_characters({ characters })
				: m.prompt_output({ characters, tokens: formatNumber(output) });
		}
		// Images count too: the input tokens are not split up by the characters of the parts.
		if (input === null || call.images.length > 0) return m.prompt_characters({ characters });
		const sent = SENT.filter((which) => text(call, which) !== '');
		const shares = splitInput(
			input,
			sent.map((which) => text(call, which))
		);
		return m.prompt_input({ characters, tokens: formatNumber(shares[sent.indexOf(part)] ?? 0) });
	});

	let failed = $state(false);
	onChange(
		() => body,
		() => (failed = false)
	);

	async function copy() {
		failed = !(await writeClipboard(body));
		if (!failed) toast.success(m.content_copied());
	}
</script>

{#snippet discarded(part: string)}{#if part}<del class="text-muted-foreground line-through">
			<span class="sr-only">{`${m.prompt_discarded()}: `}</span>{part}
		</del>{/if}{/snippet}

<Dialog.Root bind:open>
	<Dialog.Content size="xl">
		<Dialog.Header>
			<Dialog.Title>{title}</Dialog.Title>
			<Dialog.Description>{meta}</Dialog.Description>
		</Dialog.Header>
		<div class="flex flex-wrap items-center gap-3">
			<Segmented
				label={m.prompt_part()}
				value={part}
				names="wide"
				options={shown.map((entry) => ({
					value: entry.part,
					label: entry.label(),
					icon: entry.icon
				}))}
				onchange={(next) => (chosenPart = next as Part)}
			/>
			{#if calls.length > 2 && phone.current}
				<!-- On a phone more than two calls are a list to choose. -->
				<Select
					class="w-auto min-w-40"
					aria-label={m.prompt_attempt_choice()}
					value={String(attempt)}
					options={callOptions}
					onchange={(next) => (chosen = { among: calls, index: Number(next) })}
				/>
			{:else if calls.length > 1}
				<Segmented
					label={m.prompt_attempt_choice()}
					value={String(attempt)}
					options={callOptions}
					onchange={(next) => (chosen = { among: calls, index: Number(next) })}
				/>
			{/if}
			<span class="text-sm text-muted-foreground">{size}</span>
		</div>
		{#if pieces}
			<p class="text-sm text-muted-foreground">{m.prompt_discarded_note()}</p>
		{/if}
		{#if images}
			<p class="text-sm text-muted-foreground">{images}</p>
		{/if}
		<!-- It scrolls: a region the keyboard reaches, named after the part it shows. -->
		<CodeBlock
			label={shown.find((entry) => entry.part === part)?.label()}
			class="h-[min(28rem,55vh)]"
		>
			{#if pieces}{@render discarded(pieces.before)}{pieces.read}{@render discarded(
					pieces.after
				)}{:else}{body}{/if}
		</CodeBlock>
		<DialogError error={failed ? m.copy_failed() : null} />
		<Dialog.Footer class="items-center sm:justify-between">
			<p class="text-sm text-muted-foreground">
				{call?.document ? m.prompt_parts_note() : m.prompt_document_note()}
			</p>
			<div class="flex gap-2">
				<Button variant="outline" onclick={copy}>
					<Copy aria-hidden="true" />
					{m.content_copy()}
				</Button>
				<Button onclick={() => (open = false)}>{m.close()}</Button>
			</div>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
