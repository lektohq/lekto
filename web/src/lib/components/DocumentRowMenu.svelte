<script lang="ts">
	import AlarmClock from '@lucide/svelte/icons/alarm-clock';
	import Ellipsis from '@lucide/svelte/icons/ellipsis';
	import Eye from '@lucide/svelte/icons/eye';
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import FileText from '@lucide/svelte/icons/file-text';
	import Trash2 from '@lucide/svelte/icons/trash-2';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import ResubmitDialog from '#lib/components/document/ResubmitDialog.svelte';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { quoted } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { resubmissionRuleHref, weekdayDate } from '#lib/resubmission.ts';
	import { trashedToast, undoTrash } from '#lib/trash.ts';

	type Document = Pick<
		components['schemas']['DocumentDetails'],
		'id' | 'title' | 'hidden' | 'space_id' | 'resubmission'
	>;
	type RuleRef = components['schemas']['RuleRef'];

	// The menu of a row in the documents list (docs/use/documents.md, "Resubmission and
	// retention"), for a document the caller changes: open it, resubmit it, hide it or show it
	// again, put it into the trash (the toast takes it back). `onchanged` reads the list anew.
	let {
		document,
		href,
		onchanged
	}: {
		document: Document;
		href: string;
		onchanged: () => void;
	} = $props();

	let resubmitting = $state(false);
	let rules = $state<RuleRef[] | null>(null);
	let busy = $state(false);
	const path = $derived({ params: { path: { id: document.id } } });

	async function startResubmit() {
		rules = null;
		resubmitting = true;
		try {
			rules = (await unwrap(api.GET('/api/v1/documents/{id}/resubmission', path))).rules;
		} catch {
			rules = null;
		}
	}

	async function resubmit(day: string, note: string) {
		await unwrap(api.PUT('/api/v1/documents/{id}/resubmission', { ...path, body: { day, note } }));
		toast.success(m.resubmitted_one({ title: quoted(document.title), day: weekdayDate(day) }));
		onchanged();
	}

	async function act(call: () => Promise<unknown>, done: () => void) {
		busy = true;
		try {
			await call();
			done();
			onchanged();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	const hide = () =>
		act(
			() => unwrap(api.PUT('/api/v1/documents/{id}/hidden', path)),
			() => toast.success(m.hidden_one({ title: quoted(document.title) }))
		);
	const unhide = () =>
		act(
			() => unwrap(api.DELETE('/api/v1/documents/{id}/hidden', path)),
			() => toast.success(m.unhidden_one({ title: quoted(document.title) }))
		);
	const trash = () => {
		const { id, title } = document;
		return act(
			() => unwrap(api.DELETE('/api/v1/documents/{id}', path)),
			() =>
				trashedToast({
					title,
					undo: async () => {
						await undoTrash(id, title);
						onchanged();
					}
				})
		);
	};
</script>

<DropdownMenu.Root>
	<DropdownMenu.Trigger>
		{#snippet child({ props })}
			<IconButton
				{...props}
				variant="ghost"
				size="sm"
				label={m.document_row_menu({ title: document.title })}
			>
				<Ellipsis aria-hidden="true" />
			</IconButton>
		{/snippet}
	</DropdownMenu.Trigger>
	<DropdownMenu.Content align="end" class="w-56">
		<DropdownMenu.Item onSelect={() => void goto(href)}>
			<FileText aria-hidden="true" />
			{m.document_open()}
		</DropdownMenu.Item>
		<DropdownMenu.Item disabled={busy} onSelect={startResubmit}>
			<AlarmClock aria-hidden="true" />
			{m.document_resubmit_more()}
		</DropdownMenu.Item>
		<DropdownMenu.Item disabled={busy} onSelect={document.hidden ? unhide : hide}>
			{#if document.hidden}
				<Eye aria-hidden="true" />
				{m.document_unhide()}
			{:else}
				<EyeOff aria-hidden="true" />
				{m.document_hide()}
			{/if}
		</DropdownMenu.Item>
		<DropdownMenu.Separator />
		<DropdownMenu.Item variant="destructive" disabled={busy} onSelect={trash}>
			<Trash2 aria-hidden="true" />
			{m.trash_move()}
		</DropdownMenu.Item>
	</DropdownMenu.Content>
</DropdownMenu.Root>

<ResubmitDialog
	bind:open={resubmitting}
	title={m.document_resubmit()}
	submitLabel={m.document_resubmit()}
	note={document.resubmission?.note ?? ''}
	{rules}
	ruleHref={resubmissionRuleHref(document.space_id)}
	action={resubmit}
/>
