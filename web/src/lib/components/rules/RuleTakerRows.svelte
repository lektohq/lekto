<script lang="ts">
	import RuleRow from '#lib/components/rules/RuleRow.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import Select from '#lib/components/Select.svelte';
	import { userChoice, type Space, type UserName } from '#lib/masterdata.svelte.ts';
	import { takesForOther } from '#lib/intake-channels.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';

	// For whom a rule of an intake channel (a mail rule, a folder rule) takes what it takes, and
	// where it files it where that was added ("+ Aktion"): the person's personal space, or a
	// shared space they edit. A space the person does not edit (another person was chosen since)
	// stays, named so, and saving needs another choice, as `ActionRow` says it. `errors` by key
	// as the rules' `validate` gives them (`user`, `space`). Who is no admin has themselves alone
	// to choose, and leaves a rule for another person taking for them (`take_for_others`).
	let {
		userId = $bindable(),
		spaceId = $bindable(),
		users,
		spaces,
		space,
		errors = {},
		prefix,
		stored = '',
		onremovespace
	}: {
		userId: string;
		spaceId: string;
		users: readonly UserName[];
		spaces: readonly Space[];
		/** Whether the space was added. */
		space: boolean;
		errors?: Record<string, string>;
		/** The start of the ids (`mail-rule`, `folder-rule`). */
		prefix: string;
		/** Whom the stored rule takes for; none for a new one. */
		stored?: string;
		onremovespace: () => void;
	} = $props();

	const admin = $derived(session.isAdmin);
	const people = $derived(
		users
			.filter((user) => user.active || user.id === userId)
			.filter((user) => admin || user.id === session.user?.id || user.id === userId)
			.map((user) => ({ value: user.id, label: userChoice(user) }))
	);
	const fixed = $derived(!admin && takesForOther(stored, session.user?.id));
	/** The shared spaces the person edits. */
	const editable = $derived(
		spaces
			.filter(
				(entry) =>
					entry.personal_of === null &&
					entry.members.some((item) => item.user_id === userId && item.role === 'edit')
			)
			.map((entry) => ({ value: entry.id, label: entry.name }))
	);
	const unreachable = $derived(
		spaceId !== '' && !editable.some((entry) => entry.value === spaceId)
	);
	const places = $derived([
		{ value: '', label: m.mail_rule_space_personal() },
		...editable,
		...(unreachable ? [{ value: spaceId, label: m.rule_space_unreachable() }] : [])
	]);
</script>

<RuleRow label={m.mail_rule_action_user()} error={errors.user} errorId="{prefix}-user-error">
	<div class="flex min-w-0 flex-1 basis-64 flex-col gap-2">
		<SearchSelect
			id="{prefix}-user"
			aria-label={m.mail_rule_action_user()}
			aria-invalid={errors.user ? true : undefined}
			aria-describedby={errors.user ? `${prefix}-user-error` : undefined}
			title={m.mail_rule_action_user()}
			bind:value={userId}
			options={people}
			placeholder={m.rule_choose()}
			disabled={fixed}
		/>
		{#if fixed}
			<p class="text-sm text-muted-foreground">{m.intake_takes_for_admin_only()}</p>
		{/if}
	</div>
</RuleRow>

{#if space}
	<RuleRow
		label={m.rule_action_set_space()}
		error={errors.space}
		errorId="{prefix}-space-error"
		onremove={onremovespace}
	>
		<div class="flex min-w-0 flex-1 basis-64 flex-col gap-2">
			<Select
				aria-label={m.rule_action_set_space()}
				aria-invalid={errors.space ? true : undefined}
				aria-describedby={errors.space ? `${prefix}-space-error` : undefined}
				bind:value={spaceId}
				options={places}
			/>
			{#if unreachable}
				<p class="text-sm text-muted-foreground">{m.rule_space_unreachable_hint()}</p>
			{/if}
		</div>
	</RuleRow>
{/if}
