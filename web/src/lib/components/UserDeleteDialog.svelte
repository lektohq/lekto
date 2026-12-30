<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { formatNumber } from '#lib/i18n.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import ConfirmFooter from '#lib/components/ConfirmFooter.svelte';
	import Select from '#lib/components/Select.svelte';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.ts';
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import { describeError, reportError } from '#lib/errors.ts';
	import { latest } from '#lib/latest.ts';
	import type { Space, UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';
	import { cn } from '#lib/utils.ts';
	import {
		choicesOf,
		decisionsFor,
		editorOptions,
		moveTargets,
		removalBody,
		settled,
		type BlockingSpace,
		type Decision,
		type How
	} from '#lib/user-removal.ts';
	import PanelState from '#lib/components/PanelState.svelte';

	// Deleting a user: the spaces they leave behind are decided here, each
	// with a click, and all goes in one request; with none, it is a plain confirmation. Their
	// documents go to any space, whatever the reach of the lists (`scope`). What was decided stays
	// when the deletion fails, or its spaces are read anew.
	let {
		open = $bindable(false),
		userId,
		username,
		ondeleted
	}: { open?: boolean; userId: string; username: string; ondeleted: () => void } = $props();

	let blocking = $state<BlockingSpace[] | null>(null);
	let spaces = $state<Space[]>([]);
	let users = $state<UserName[]>([]);
	let decisions = $state<Record<string, Decision>>({});
	let problem = $state<string | null>(null);
	let busy = $state(false);

	const begin = latest();
	async function load() {
		const current = begin();
		try {
			const [removal, everySpace, everyUser] = await Promise.all([
				unwrap(api.GET('/api/v1/users/{id}/removal', { params: { path: { id: userId } } })),
				unwrap(api.GET('/api/v1/spaces', { params: { query: { all_users: true } } })),
				unwrap(api.GET('/api/v1/users'))
			]);
			if (!current()) return;
			[blocking, spaces, users, problem] = [removal.blocking_spaces, everySpace, everyUser, null];
			decisions = decisionsFor(blocking, decisions, ({ how, target }) =>
				(how === 'move_to' ? targets : editors).some((option) => option.value === target)
			);
		} catch (error) {
			if (current()) problem = describeError(error);
		}
	}

	$effect(() => {
		if (!open) return;
		[blocking, problem, decisions] = [null, null, {}];
		void load();
	});

	const targets = $derived(moveTargets(spaces, users, userId, blocking ?? [], session.user?.id));
	const editors = $derived(editorOptions(users, userId));
	const ready = $derived(blocking !== null && settled(blocking, decisions));

	const HOW_LABELS: Record<How, () => string> = {
		remove: () => m.user_delete_remove(),
		move_to: () => m.user_delete_move(),
		editor: () => m.user_delete_editor()
	};

	function title(space: BlockingSpace): string {
		const name = space.personal ? m.user_delete_personal({ name: username }) : space.name;
		return m.user_delete_space({ name, count: formatNumber(space.documents) });
	}

	async function confirm(event: Event) {
		event.preventDefault();
		if (!blocking || !ready) return;
		busy = true;
		try {
			await unwrap(
				api.DELETE('/api/v1/users/{id}', {
					params: { path: { id: userId } },
					body: removalBody(blocking, decisions)
				})
			);
			toast.success(m.user_deleted());
			open = false;
			ondeleted();
		} catch (error) {
			reportError(error);
			// Refused: what stops the deletion, or what was picked, changed meanwhile.
			if (error instanceof ApiError && [404, 409, 422].includes(error.status)) await load();
		} finally {
			busy = false;
		}
	}
</script>

<!-- Nothing closes it while the user is deleted (web/DESIGN.md, "Footers"). -->
<AlertDialog.Root bind:open={() => open, (next) => void ((next || !busy) && (open = next))}>
	<AlertDialog.Content size="md">
		<AlertDialog.Header>
			<AlertDialog.Title>{m.user_delete_named({ name: username })}</AlertDialog.Title>
			<AlertDialog.Description class="flex flex-col gap-2">
				<span>{m.user_delete_confirm({ name: username })}</span>
				<span>{m.user_delete_keeps({ name: username })}</span>
			</AlertDialog.Description>
		</AlertDialog.Header>
		<PanelState {problem} loading={blocking === null} onretry={load} />
		{#if blocking && blocking.length > 0}
			<div class="flex max-h-[55vh] flex-col gap-4 overflow-auto">
				<p class="text-sm">{m.user_delete_spaces()}</p>
				{#each blocking as space (space.space_id)}
					{const decision = $derived(decisions[space.space_id])}
					<fieldset class={cn(cardVariants({ size: 'sm' }), 'flex flex-col gap-2')}>
						<legend class="px-1 text-sm font-medium">{title(space)}</legend>
						{#if choicesOf(space).length > 1}
							<Select
								aria-label={m.user_delete_how({ name: title(space) })}
								value={decision?.how ?? ''}
								options={choicesOf(space).map((how) => ({ value: how, label: HOW_LABELS[how]() }))}
								onchange={(how) => (decisions[space.space_id] = { how: how as How, target: '' })}
							/>
						{:else}
							<span class="text-sm text-muted-foreground">{HOW_LABELS[choicesOf(space)[0]]()}</span>
						{/if}
						{#if decision?.how === 'move_to'}
							<Select
								aria-label={m.user_delete_choose_space()}
								value={decision.target}
								options={[{ value: '', label: m.user_delete_choose_space() }, ...targets]}
								onchange={(target) => (decisions[space.space_id] = { how: 'move_to', target })}
							/>
						{:else if decision?.how === 'editor'}
							<Select
								aria-label={m.user_delete_choose_user()}
								value={decision.target}
								options={[{ value: '', label: m.user_delete_choose_user() }, ...editors]}
								onchange={(target) => (decisions[space.space_id] = { how: 'editor', target })}
							/>
						{/if}
					</fieldset>
				{/each}
			</div>
		{/if}
		<ConfirmFooter
			label={m.user_delete_named({ name: username })}
			{busy}
			disabled={!ready}
			onconfirm={confirm}
		/>
	</AlertDialog.Content>
</AlertDialog.Root>
