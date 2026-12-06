<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-shell.md`.
	// The key of a shortcut at the end of a search field (web/DESIGN.md, "Fields"): `/` of the
	// search, F of the filters' search (`lib/key-shortcut.ts`). A hint for the eye only: a
	// screen reader does not read the key.
	let { key }: { key: string } = $props();
</script>

<kbd
	class="rounded-md border bg-card px-1.5 font-mono text-micro leading-5 text-muted-foreground"
	aria-hidden="true"
>
	{key}
</kbd>
