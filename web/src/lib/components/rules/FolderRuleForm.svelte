<script lang="ts">
	import AddActionMenu from '#lib/components/rules/AddActionMenu.svelte';
	import ConditionGroup, { type RowMoves } from '#lib/components/rules/ConditionGroup.svelte';
	import RuleFormFoot from '#lib/components/rules/RuleFormFoot.svelte';
	import RuleFormHead from '#lib/components/rules/RuleFormHead.svelte';
	import RuleRow from '#lib/components/rules/RuleRow.svelte';
	import RuleTakerRows from '#lib/components/rules/RuleTakerRows.svelte';
	import InfoTip from '#lib/components/InfoTip.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import Select from '#lib/components/Select.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import {
		FILE_TYPES,
		FOLDER_FIELD_LABELS,
		FOLDER_FIELD_OPERATORS,
		fileTypeLabel
	} from '#lib/folder-fields.ts';
	import {
		canAddCondition,
		canAddGroup,
		changeField,
		FIELDS,
		folderOperatorLabel,
		FOLDER_VALUE_MAX,
		newCondition,
		type FolderConditionNode,
		type FolderField,
		type FolderRuleForm
	} from '#lib/folder-rules.ts';
	import type { IntakeFolder } from '#lib/intake-folders.ts';
	import type { Space, UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	// The editor of a folder rule, in the frame of the mail rule's: name and priority, the
	// folder it belongs to, the conditions on the file in the tree every rule has
	// (`ConditionGroup`): its subfolder and its name (a pattern of paths explained beside it)
	// and its type; then for whom it takes the file and, where added ("+ Aktion"), the space.
	// `errors` are by key as `validate` gives them (name, priority, folder, user, space, a
	// condition's or a group's key); `error` is the line above the buttons.
	let {
		form,
		folders,
		users,
		spaces,
		stored = '',
		errors = {},
		busy = false,
		error = null,
		cancelHref,
		oncancel,
		onsubmit
	}: {
		form: FolderRuleForm;
		folders: IntakeFolder[];
		users: UserName[];
		spaces: Space[];
		/** Whom the stored rule takes for; none for a new one. */
		stored?: string;
		errors?: Record<string, string>;
		busy?: boolean;
		error?: string | null;
		cancelHref: string;
		oncancel?: () => void;
		onsubmit: () => void;
	} = $props();

	const fieldOptions = FIELDS.map((field) => ({
		value: field,
		label: FOLDER_FIELD_LABELS[field]()
	}));
	const typeOptions = FILE_TYPES.map((type) => ({ value: type, label: fileTypeLabel(type) }));
</script>

<form
	class="flex flex-col gap-6"
	novalidate
	onsubmit={(event) => {
		event.preventDefault();
		if (!busy) onsubmit();
	}}
>
	<RuleFormHead
		bind:name={form.name}
		bind:priority={form.priority}
		{errors}
		prefix="folder-rule"
		priorityInfo={m.folder_rule_priority_info()}
	/>

	<Field.Field>
		<Field.Label for="folder-rule-folder">{m.folder_rule_folder()}</Field.Label>
		<Select
			id="folder-rule-folder"
			bind:value={form.folderId}
			options={folders.map((entry) => ({ value: entry.id, label: entry.name }))}
			aria-invalid={errors.folder ? true : undefined}
			aria-describedby={errors.folder ? 'folder-rule-folder-error' : undefined}
		/>
		{#if errors.folder}<Field.Error id="folder-rule-folder-error">
				{errors.folder}
			</Field.Error>{/if}
	</Field.Field>

	<section class="flex flex-col gap-3" aria-labelledby="folder-rule-conditions">
		<SectionTitle id="folder-rule-conditions">{m.rule_conditions()}</SectionTitle>
		{#snippet conditionRow(condition: FolderConditionNode, moves: RowMoves)}
			{@const invalid = Boolean(errors[condition.key])}
			{@const errorId = `folder-rule-${condition.key}-error`}
			<RuleRow key={condition.key} error={errors[condition.key]} {errorId} moves {...moves}>
				<Select
					aria-label={m.rule_condition_subject()}
					value={condition.field}
					options={fieldOptions}
					onchange={(field) => changeField(condition, field as FolderField)}
					class="w-full sm:w-44"
				/>
				<Select
					aria-label={m.rule_condition_operator()}
					bind:value={condition.op}
					options={FOLDER_FIELD_OPERATORS[condition.field].map((op) => ({
						value: op,
						label: folderOperatorLabel(condition.field, op)
					}))}
					class="w-full sm:w-48"
				/>
				<div class="min-w-0 flex-1 basis-56">
					{#if condition.field === 'file_type'}
						<Select
							aria-label={m.rule_condition_value()}
							aria-invalid={invalid || undefined}
							aria-describedby={invalid ? errorId : undefined}
							bind:value={condition.value}
							options={typeOptions}
						/>
					{:else if condition.op === 'matches'}
						<div class="flex items-center gap-1">
							<Input
								aria-label={m.rule_condition_value()}
								aria-invalid={invalid || undefined}
								aria-describedby={invalid ? errorId : undefined}
								placeholder={m.rule_path_pattern_placeholder()}
								bind:value={condition.value}
								maxlength={FOLDER_VALUE_MAX}
								class="font-mono"
							/>
							<InfoTip label={m.hint_about({ name: m.rule_path_pattern() })} size="sm" class="w-80">
								<p>{m.rule_path_pattern_hint()}</p>
							</InfoTip>
						</div>
					{:else}
						<Input
							aria-label={m.rule_condition_value()}
							aria-invalid={invalid || undefined}
							aria-describedby={invalid ? errorId : undefined}
							bind:value={condition.value}
							maxlength={FOLDER_VALUE_MAX}
						/>
					{/if}
				</div>
			</RuleRow>
		{/snippet}
		<ConditionGroup
			group={form.conditions}
			root
			{errors}
			row={conditionRow}
			newCondition={() => newCondition()}
			canAddCondition={canAddCondition(form)}
			canAddGroup={(group) => canAddGroup(form, group)}
			empty={m.folder_rule_every_hint()}
		/>
	</section>

	<section class="flex flex-col gap-3" aria-labelledby="folder-rule-actions">
		<SectionTitle id="folder-rule-actions">{m.rule_actions()}</SectionTitle>
		<RuleTakerRows
			bind:userId={form.userId}
			bind:spaceId={form.spaceId}
			{users}
			{spaces}
			space={form.space}
			{errors}
			prefix="folder-rule"
			{stored}
			onremovespace={() => {
				form.space = false;
				form.spaceId = '';
			}}
		/>
		{#if !form.space}
			<AddActionMenu
				groups={[
					{
						items: [
							{
								key: 'space',
								label: m.rule_action_set_space(),
								onselect: () => (form.space = true)
							}
						]
					}
				]}
			/>
		{/if}
	</section>

	<RuleFormFoot {error} held={busy} {cancelHref} {oncancel} />
</form>
