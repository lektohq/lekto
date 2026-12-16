<script lang="ts">
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { formatDate, quoted } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { userName, type UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import type { Hidden } from '#lib/resubmission.ts';

	// A hidden document, above its view (docs/use/documents.md, "Resubmission and retention"):
	// since when, by whom or by which rule, and that lists, the search, the sums and the
	// overview leave it out. Its editors show it again; a rule does not hide it anew for the day
	// that has passed.
	let {
		id,
		title,
		hidden,
		users,
		editable,
		onshown
	}: {
		id: string;
		title: string;
		hidden: Hidden;
		users: readonly UserName[];
		/** Its editors show it again. */
		editable: boolean;
		/** It is shown again: the view reads it anew. */
		onshown: () => void;
	} = $props();

	let busy = $state(false);
	// The rule that hid it, by its name where the caller may read it: asked once per rule, not
	// each time the view reads the document anew; the answer for a rule since replaced is dropped.
	const ruleId = $derived(hidden.rule_id);
	let rule = $state<string | null>(null);
	const begin = latest();
	$effect(() => {
		const asked = ruleId;
		const current = begin();
		rule = null;
		if (!asked) return;
		unwrap(api.GET('/api/v1/rules/{id}', { params: { path: { id: asked } } })).then(
			(found) => {
				if (current()) rule = found.name;
			},
			() => {
				if (current()) rule = null;
			}
		);
	});

	const by = $derived(
		ruleId
			? rule
				? m.hidden_by_rule({ rule: quoted(rule) })
				: m.hidden_by_some_rule()
			: hidden.by
				? m.hidden_by({ name: userName(users, hidden.by) })
				: null
	);

	async function show() {
		busy = true;
		try {
			await unwrap(api.DELETE('/api/v1/documents/{id}/hidden', { params: { path: { id } } }));
			toast.success(m.unhidden_one({ title: quoted(title) }));
			onshown();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}
</script>

<Alert.Root role="status" class="flex flex-wrap items-start gap-x-2.5 gap-y-3">
	<EyeOff class="mt-0.5 shrink-0" aria-hidden="true" />
	<div class="flex min-w-0 flex-1 basis-64 flex-col gap-0.5">
		<Alert.Title>{m.hidden_banner_title({ date: formatDate(hidden.since) })}</Alert.Title>
		<Alert.Description>
			{[by ? `${by}.` : null, m.hidden_banner_text()].filter(Boolean).join(' ')}
		</Alert.Description>
	</div>
	{#if editable}
		<Button size="sm" {busy} onclick={show} class="max-sm:w-full">{m.document_unhide()}</Button>
	{/if}
</Alert.Root>
