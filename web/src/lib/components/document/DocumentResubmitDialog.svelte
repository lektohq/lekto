<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import ResubmitDialog from '#lib/components/document/ResubmitDialog.svelte';
	import { quoted } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { resubmissionRuleHref, weekdayDate } from '#lib/resubmission.ts';
	import { onChange } from '#lib/watch.svelte.ts';

	type Document = Pick<
		components['schemas']['DocumentDetails'],
		'id' | 'title' | 'space_id' | 'resubmission'
	>;
	type Named = components['schemas']['NamedOut'];

	// "Wiedervorlegen" for one document: asks for the rules that react to its resubmission each
	// time it opens (without them nothing is said of rules), sets it and says so.
	let {
		open = $bindable(false),
		document,
		onchanged
	}: {
		open?: boolean;
		document: Document;
		/** It is set, as the API now holds it: the view reads the document anew. */
		onchanged: (set: components['schemas']['ResubmissionState']) => void;
	} = $props();

	let rules = $state<Named[] | null>(null);
	const path = $derived({ params: { path: { id: document.id } } });

	const begin = latest();
	onChange(
		() => open,
		async () => {
			const current = begin();
			rules = null;
			if (!open) return;
			const found = await unwrap(api.GET('/api/v1/documents/{id}/resubmission', path)).catch(
				() => null
			);
			if (current()) rules = found?.rules ?? null;
		}
	);

	async function resubmit(day: string, note: string) {
		const set = await unwrap(
			api.PUT('/api/v1/documents/{id}/resubmission', { ...path, body: { day, note } })
		);
		toast.success(m.resubmitted_one({ title: quoted(document.title), day: weekdayDate(day) }));
		onchanged(set);
	}
</script>

<ResubmitDialog
	bind:open
	title={m.document_resubmit()}
	submitLabel={m.document_resubmit()}
	day={document.resubmission?.day ?? null}
	note={document.resubmission?.note ?? ''}
	{rules}
	ruleHref={resubmissionRuleHref(document.space_id)}
	action={resubmit}
/>
