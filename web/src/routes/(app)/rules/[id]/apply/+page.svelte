<script lang="ts">
	import { page } from '$app/state';
	import RuleApply from '#lib/components/rules/RuleApply.svelte';
</script>

{#key page.params.id}
	<RuleApply id={page.params.id ?? ''} />
{/key}
